from __future__ import annotations

from datetime import date, datetime

from parking_manager.database import DatabaseManager
from parking_manager.models import (
    ISO_DATE,
    Car,
    DailyOrder,
    DailyOrderEntry,
    EventType,
    IndividualPermit,
    ParkingEvent,
    to_iso_datetime,
)


class CarRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def add_car(self, car: Car) -> int:
        cursor = self.db.execute(
            "INSERT INTO cars (license_plate, model, location, plate_suffix) VALUES (?, ?, ?, ?)",
            (car.license_plate, car.model, car.location, car.plate_suffix),
        )
        return int(cursor.lastrowid)

    def add_cars(self, cars: list[Car]) -> list[int]:
        """Insert the entire batch or roll back all rows and vocabulary changes."""
        ids: list[int] = []
        with self.db.connection:
            for car in cars:
                cursor = self.db.connection.execute(
                    "INSERT INTO cars (license_plate, model, location, plate_suffix) VALUES (?, ?, ?, ?)",
                    (car.license_plate, car.model, car.location, car.plate_suffix),
                )
                ids.append(int(cursor.lastrowid))
        return ids

    def update_car(self, car: Car) -> None:
        self.db.execute(
            "UPDATE cars SET license_plate = ?, model = ?, location = ?, plate_suffix = ? WHERE id = ?",
            (car.license_plate, car.model, car.location, car.plate_suffix, car.id),
        )

    def delete_car(self, car_id: int) -> None:
        self.db.execute("DELETE FROM cars WHERE id = ?", (car_id,))

    def get_car(self, car_id: int) -> Car | None:
        row = self.db.fetch_one("SELECT * FROM cars WHERE id = ?", (car_id,))
        if row is None:
            return None
        return Car(row["id"], row["license_plate"], row["model"], row["location"], row["plate_suffix"])

    def list_cars(self) -> list[Car]:
        rows = self.db.fetch_all("SELECT * FROM cars ORDER BY license_plate COLLATE NOCASE, plate_suffix COLLATE NOCASE, id")
        return [Car(row["id"], row["license_plate"], row["model"], row["location"], row["plate_suffix"]) for row in rows]

    def set_plate_suffix(self, car_ids: list[int], suffix: str) -> tuple[int, int]:
        ids = list(dict.fromkeys(car_ids))
        updated = skipped = 0
        # A collision on any numbered row rolls back the whole operation,
        # including vocabulary updates done by database triggers.
        with self.db.connection:
            for car_id in ids:
                cursor = self.db.connection.execute(
                    "UPDATE cars SET plate_suffix = ? WHERE id = ? AND license_plate IS NOT NULL",
                    (suffix, car_id),
                )
                if cursor.rowcount == 1:
                    updated += 1
                else:
                    row = self.db.fetch_one("SELECT license_plate FROM cars WHERE id = ?", (car_id,))
                    if row is None:
                        raise ValueError(f"Car #{car_id} no longer exists")
                    skipped += 1
        return updated, skipped

    def list_plate_suffixes(self) -> list[str]:
        rows = self.db.fetch_all("SELECT name FROM plate_suffixes")
        return sorted((row["name"] for row in rows), key=lambda name: (name.casefold(), name))

    def list_models(self) -> list[str]:
        rows = self.db.fetch_all("SELECT name FROM car_models")
        return sorted((row["name"] for row in rows), key=lambda name: (name.casefold(), name))

    def list_locations(self) -> list[str]:
        rows = self.db.fetch_all("SELECT name FROM car_locations")
        return sorted((row["name"] for row in rows), key=lambda name: (name.casefold(), name))


class PermitRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def add_permit(self, permit: IndividualPermit) -> int:
        cursor = self.db.execute(
            "INSERT INTO individual_permits (car_id, start_date, end_date) VALUES (?, ?, ?)",
            (permit.car_id, to_iso_datetime(permit.start_date), to_iso_datetime(permit.end_date)),
        )
        return int(cursor.lastrowid)

    def update_permit(self, permit: IndividualPermit) -> None:
        self.db.execute(
            "UPDATE individual_permits SET car_id = ?, start_date = ?, end_date = ? WHERE id = ?",
            (permit.car_id, to_iso_datetime(permit.start_date), to_iso_datetime(permit.end_date), permit.id),
        )

    def delete_permit(self, permit_id: int) -> None:
        self.db.execute("DELETE FROM individual_permits WHERE id = ?", (permit_id,))

    def list_permits(self) -> list[IndividualPermit]:
        rows = self.db.fetch_all("SELECT * FROM individual_permits ORDER BY start_date DESC")
        return [
            IndividualPermit(
                row["id"],
                row["car_id"],
                datetime.fromisoformat(row["start_date"]),
                datetime.fromisoformat(row["end_date"]),
            )
            for row in rows
        ]

    def has_valid_permit(self, car_id: int, moment: datetime) -> bool:
        iso_moment = to_iso_datetime(moment)
        return (
            self.db.fetch_one(
                """
                SELECT 1
                FROM individual_permits
                WHERE car_id = ?
                  AND start_date <= ?
                  AND end_date >= ?
                LIMIT 1
                """,
                (car_id, iso_moment, iso_moment),
            )
            is not None
        )


class DailyOrderRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def add_order(self, order: DailyOrder) -> int:
        with self.db.connection:
            cursor = self.db.connection.execute(
                "INSERT INTO daily_orders (order_date) VALUES (?)",
                (order.order_date.isoformat(),),
            )
            order_id = int(cursor.lastrowid)
            self.db.connection.executemany(
                "INSERT INTO daily_order_entries (order_id, car_id, permit_id) VALUES (?, ?, ?)",
                [(order_id, e.car_id, e.permit_id) for e in order.entries],
            )
        return order_id

    def ensure_order(self, day: date) -> DailyOrder:
        self.db.execute(
            "INSERT INTO daily_orders (order_date) VALUES (?) ON CONFLICT(order_date) DO NOTHING",
            (day.isoformat(),),
        )
        order = self.get_order(day)
        assert order is not None
        return order

    def get_order(self, day: date) -> DailyOrder | None:
        row = self.db.fetch_one(
            "SELECT id, order_date FROM daily_orders WHERE order_date = ?", (day.isoformat(),)
        )
        return self._load_order(row) if row is not None else None

    def _load_order(self, row) -> DailyOrder:
        entries = self.db.fetch_all(
            "SELECT car_id, permit_id FROM daily_order_entries WHERE order_id = ? ORDER BY car_id",
            (row["id"],),
        )
        return DailyOrder(
            row["id"], date.fromisoformat(row["order_date"]),
            [DailyOrderEntry(e["car_id"], e["permit_id"]) for e in entries],
        )

    def list_orders(self) -> list[DailyOrder]:
        return [self._load_order(row) for row in self.db.fetch_all(
            "SELECT id, order_date FROM daily_orders ORDER BY order_date DESC"
        )]

    def change_date(self, order_id: int, day: date) -> None:
        self.db.execute(
            "UPDATE daily_orders SET order_date = ? WHERE id = ?", (day.isoformat(), order_id)
        )

    def delete_order(self, order_id: int) -> None:
        self.db.execute("DELETE FROM daily_orders WHERE id = ?", (order_id,))

    def add_entry(self, order_id: int, entry: DailyOrderEntry) -> None:
        self.db.execute(
            "INSERT INTO daily_order_entries (order_id, car_id, permit_id) VALUES (?, ?, ?)",
            (order_id, entry.car_id, entry.permit_id),
        )

    def add_entries(self, order_id: int, entries: list[DailyOrderEntry]) -> None:
        with self.db.connection:
            self.db.connection.executemany(
                "INSERT INTO daily_order_entries (order_id, car_id, permit_id) VALUES (?, ?, ?)",
                [(order_id, e.car_id, e.permit_id) for e in entries],
            )

    def add_cars_for_date(self, day: date, car_ids: list[int]) -> tuple[int, int]:
        """Add missing cars atomically; preserve existing order entries."""
        ids = list(dict.fromkeys(car_ids))
        if not ids:
            return 0, 0
        date_text = day.isoformat()
        added = 0
        with self.db.connection:
            self.db.connection.execute(
                "INSERT INTO daily_orders (order_date) VALUES (?) ON CONFLICT(order_date) DO NOTHING",
                (date_text,),
            )
            order_id = self.db.connection.execute(
                "SELECT id FROM daily_orders WHERE order_date = ?", (date_text,)
            ).fetchone()["id"]
            for car_id in ids:
                # Match the entry dialog: auto-link only when exactly one
                # permit overlaps the selected calendar date.
                cursor = self.db.connection.execute(
                    """
                    INSERT INTO daily_order_entries (order_id, car_id, permit_id)
                    VALUES (?, ?, (
                        SELECT CASE WHEN COUNT(*) = 1 THEN MIN(id) ELSE NULL END
                        FROM individual_permits
                        WHERE car_id = ? AND substr(start_date, 1, 10) <= ?
                            AND substr(end_date, 1, 10) >= ?
                    ))
                    ON CONFLICT(order_id, car_id) DO NOTHING
                    """,
                    (order_id, car_id, car_id, date_text, date_text),
                )
                added += cursor.rowcount
        return added, len(ids) - added

    def update_entry(self, order_id: int, old_car_id: int, entry: DailyOrderEntry) -> None:
        self.db.execute(
            "UPDATE daily_order_entries SET car_id = ?, permit_id = ? WHERE order_id = ? AND car_id = ?",
            (entry.car_id, entry.permit_id, order_id, old_car_id),
        )

    def delete_entry(self, order_id: int, car_id: int) -> None:
        self.db.execute(
            "DELETE FROM daily_order_entries WHERE order_id = ? AND car_id = ?", (order_id, car_id)
        )

    def is_car_on_daily_list(self, car_id: int, day: date) -> bool:
        return self.db.fetch_one(
            """
            SELECT 1 FROM daily_order_entries e
            JOIN daily_orders o ON o.id = e.order_id
            WHERE e.car_id = ? AND o.order_date = ?
            """, (car_id, day.isoformat())
        ) is not None


class ParkingEventRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def add_event(self, event: ParkingEvent) -> int:
        cursor = self.db.execute(
            "INSERT INTO parking_events (car_id, event_type, timestamp) VALUES (?, ?, ?)",
            (event.car_id, event.event_type, to_iso_datetime(event.timestamp)),
        )
        return int(cursor.lastrowid)

    def update_event(self, event: ParkingEvent) -> None:
        self.db.execute(
            "UPDATE parking_events SET car_id = ?, event_type = ?, timestamp = ? WHERE id = ?",
            (event.car_id, event.event_type, to_iso_datetime(event.timestamp), event.id),
        )

    def delete_event(self, event_id: int) -> None:
        self.db.execute("DELETE FROM parking_events WHERE id = ?", (event_id,))

    def list_events(self) -> list[ParkingEvent]:
        rows = self.db.fetch_all("SELECT * FROM parking_events ORDER BY timestamp DESC")
        return [
            ParkingEvent(row["id"], row["car_id"], row["event_type"], datetime.fromisoformat(row["timestamp"]))
            for row in rows
        ]

    def log(self, car_id: int, event_type: EventType) -> int:
        return self.add_event(ParkingEvent(None, car_id, event_type, datetime.now()))
