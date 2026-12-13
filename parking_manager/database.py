from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


class DatabaseManager:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.connection = sqlite3.connect(db_path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        try:
            self.initialize_schema()
        except Exception:
            self.connection.close()
            raise

    def initialize_schema(self) -> None:
        self.migrate_license_plates()
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS cars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                license_plate TEXT,
                model TEXT NOT NULL,
                location TEXT NOT NULL,
                plate_suffix TEXT NOT NULL DEFAULT '',
                UNIQUE (license_plate, plate_suffix),
                CHECK (license_plate IS NOT NULL OR plate_suffix = '')
            );

            CREATE TABLE IF NOT EXISTS car_models (
                name TEXT PRIMARY KEY NOT NULL CHECK(length(trim(name)) > 0)
            );

            CREATE TABLE IF NOT EXISTS car_locations (
                name TEXT PRIMARY KEY NOT NULL CHECK(length(trim(name)) > 0)
            );

            CREATE TABLE IF NOT EXISTS plate_suffixes (
                name TEXT PRIMARY KEY NOT NULL CHECK(length(trim(name)) > 0)
            );

            CREATE TRIGGER IF NOT EXISTS remember_plate_suffix_insert
            AFTER INSERT ON cars
            WHEN length(trim(NEW.plate_suffix)) > 0
            BEGIN
                INSERT OR IGNORE INTO plate_suffixes (name) VALUES (NEW.plate_suffix);
            END;

            CREATE TRIGGER IF NOT EXISTS remember_plate_suffix_update
            AFTER UPDATE OF plate_suffix ON cars
            WHEN length(trim(NEW.plate_suffix)) > 0
            BEGIN
                INSERT OR IGNORE INTO plate_suffixes (name) VALUES (NEW.plate_suffix);
            END;

            INSERT OR IGNORE INTO plate_suffixes (name)
                SELECT DISTINCT plate_suffix FROM cars WHERE length(trim(plate_suffix)) > 0;

            -- Retain vocabulary even after a car is edited or deleted.
            CREATE TRIGGER IF NOT EXISTS remember_car_values_insert
            AFTER INSERT ON cars
            BEGIN
                INSERT OR IGNORE INTO car_models (name)
                    SELECT NEW.model WHERE length(trim(NEW.model)) > 0;
                INSERT OR IGNORE INTO car_locations (name)
                    SELECT NEW.location WHERE length(trim(NEW.location)) > 0;
            END;

            CREATE TRIGGER IF NOT EXISTS remember_car_values_update
            AFTER UPDATE OF model, location ON cars
            BEGIN
                INSERT OR IGNORE INTO car_models (name)
                    SELECT NEW.model WHERE length(trim(NEW.model)) > 0;
                INSERT OR IGNORE INTO car_locations (name)
                    SELECT NEW.location WHERE length(trim(NEW.location)) > 0;
            END;

            -- Idempotent backfill for existing databases.
            INSERT OR IGNORE INTO car_models (name)
                SELECT DISTINCT model FROM cars WHERE length(trim(model)) > 0;
            INSERT OR IGNORE INTO car_locations (name)
                SELECT DISTINCT location FROM cars WHERE length(trim(location)) > 0;

            CREATE TABLE IF NOT EXISTS individual_permits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                car_id INTEGER NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                FOREIGN KEY (car_id) REFERENCES cars(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS daily_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_date TEXT NOT NULL UNIQUE
            );

            CREATE TABLE IF NOT EXISTS daily_order_entries (
                order_id INTEGER NOT NULL REFERENCES daily_orders(id) ON DELETE CASCADE,
                car_id INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
                permit_id INTEGER REFERENCES individual_permits(id) ON DELETE SET NULL,
                PRIMARY KEY (order_id, car_id)
            );

            CREATE TRIGGER IF NOT EXISTS daily_entry_permit_insert
            BEFORE INSERT ON daily_order_entries
            WHEN NEW.permit_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM individual_permits
                WHERE id = NEW.permit_id AND car_id = NEW.car_id
            )
            BEGIN
                SELECT RAISE(ABORT, 'Permit must belong to the selected car');
            END;

            CREATE TRIGGER IF NOT EXISTS daily_entry_permit_update
            BEFORE UPDATE OF permit_id, car_id ON daily_order_entries
            WHEN NEW.permit_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM individual_permits
                WHERE id = NEW.permit_id AND car_id = NEW.car_id
            )
            BEGIN
                SELECT RAISE(ABORT, 'Permit must belong to the selected car');
            END;

            CREATE TRIGGER IF NOT EXISTS referenced_permit_car_update
            BEFORE UPDATE OF car_id ON individual_permits
            WHEN NEW.car_id != OLD.car_id AND EXISTS (
                SELECT 1 FROM daily_order_entries WHERE permit_id = OLD.id
            )
            BEGIN
                SELECT RAISE(ABORT, 'Cannot change the car of a permit referenced by a daily order');
            END;

            CREATE TABLE IF NOT EXISTS parking_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                car_id INTEGER NOT NULL,
                event_type TEXT NOT NULL CHECK(event_type IN ('entering', 'leaving')),
                timestamp TEXT NOT NULL,
                FOREIGN KEY (car_id) REFERENCES cars(id) ON DELETE CASCADE
            );
            """
        )
        self.connection.commit()
        self.migrate_daily_orders()

    def migrate_license_plates(self) -> None:
        # Rebuild either legacy cars schema to support nullable plates and
        # composite uniqueness. Keep IDs, text, suffixes and the sequence.
        columns = {row["name"]: row for row in self.connection.execute("PRAGMA table_info(cars)")}
        if not columns:
            return
        has_suffix = "plate_suffix" in columns
        if has_suffix and not columns["license_plate"]["notnull"]:
            return
        suffix_expression = "plate_suffix" if has_suffix else "''"

        # SQLite requires disabling FK enforcement outside the transaction
        # for a parent-table rebuild. Validate before committing and restore it.
        self.connection.execute("PRAGMA foreign_keys = OFF")
        try:
            with self.connection:
                self.connection.execute("BEGIN IMMEDIATE")
                sequence = self.connection.execute(
                    "SELECT seq FROM sqlite_sequence WHERE name = 'cars'"
                ).fetchone()
                self.connection.execute("""
                    CREATE TABLE cars_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        license_plate TEXT,
                        model TEXT NOT NULL,
                        location TEXT NOT NULL,
                        plate_suffix TEXT NOT NULL DEFAULT '',
                        UNIQUE (license_plate, plate_suffix),
                        CHECK (license_plate IS NOT NULL OR plate_suffix = '')
                    )
                """)
                self.connection.execute(f"""
                    INSERT INTO cars_new (id, license_plate, model, location, plate_suffix)
                    SELECT id, license_plate, model, location, {suffix_expression} FROM cars
                """)
                self.connection.execute("DROP TABLE cars")
                self.connection.execute("ALTER TABLE cars_new RENAME TO cars")
                if sequence is not None:
                    self.connection.execute(
                        "INSERT INTO sqlite_sequence (name, seq) "
                        "SELECT 'cars', ? WHERE NOT EXISTS "
                        "(SELECT 1 FROM sqlite_sequence WHERE name = 'cars')",
                        (sequence["seq"],),
                    )
                    self.connection.execute(
                        "UPDATE sqlite_sequence SET seq = MAX(seq, ?) WHERE name = 'cars'",
                        (sequence["seq"],),
                    )
                if self.connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise sqlite3.IntegrityError("Foreign key check failed during plate migration")
        finally:
            self.connection.execute("PRAGMA foreign_keys = ON")

    def migrate_daily_orders(self) -> None:
        # Remove the legacy table only after a successful transactional migration.
        with self.connection:
            self.connection.execute("BEGIN IMMEDIATE")
            if self.connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'daily_car_list'"
            ).fetchone() is None:
                return

            conflict = self.connection.execute(
                """
                SELECT list_date, car_id FROM daily_car_list
                GROUP BY list_date, car_id
                HAVING COUNT(DISTINCT permit_id) > 1
                    OR (COUNT(permit_id) > 0 AND COUNT(permit_id) < COUNT(*))
                LIMIT 1
                """
            ).fetchone()
            if conflict is not None:
                raise ValueError(
                    f"Conflicting legacy daily entries for {conflict['list_date']}, "
                    f"car #{conflict['car_id']}; resolve duplicates before migration."
                )

            invalid = self.connection.execute(
                """
                SELECT d.id FROM daily_car_list d
                LEFT JOIN individual_permits p ON p.id = d.permit_id
                WHERE d.permit_id IS NOT NULL
                    AND (p.id IS NULL OR p.car_id != d.car_id)
                LIMIT 1
                """
            ).fetchone()
            if invalid is not None:
                raise ValueError(
                    f"Legacy daily entry #{invalid['id']} references a permit for another car "
                    "or a missing permit; correct it before migration."
                )

            self.connection.execute(
                "INSERT INTO daily_orders (order_date) SELECT DISTINCT list_date FROM daily_car_list"
            )
            self.connection.execute(
                """
                INSERT INTO daily_order_entries (order_id, car_id, permit_id)
                SELECT DISTINCT o.id, d.car_id, d.permit_id
                FROM daily_car_list d JOIN daily_orders o ON o.order_date = d.list_date
                """
            )
            self.connection.execute("DROP TABLE daily_car_list")

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        with self.connection:
            return self.connection.execute(sql, params)

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        return list(self.connection.execute(sql, params))

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        return self.connection.execute(sql, params).fetchone()

    def close(self) -> None:
        self.connection.close()
