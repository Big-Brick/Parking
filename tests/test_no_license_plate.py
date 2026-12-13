import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QDialog, QWidget
from parking_manager.database import DatabaseManager
from parking_manager.dialogs import CarDialog
from parking_manager.models import Car, IndividualPermit, car_label
from parking_manager.repositories import CarRepository
from parking_manager.service import ParkingService


class NoLicensePlateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "parking.db"
        self.db = DatabaseManager(self.path)
        self.cars = CarRepository(self.db)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_multiple_unnumbered_cars_and_search(self):
        a = self.cars.add_car(Car(None, None, "M", "L"))
        b = self.cars.add_car(Car(None, None, "M", "L"))
        self.assertNotEqual(a, b)
        service = ParkingService(self.db)
        self.assertCountEqual([r.car_id for r in service.car_rows(None, "Б/Н")], [a, b])
        self.assertEqual(self.cars.get_car(a).full_license_plate, "б/н")
        self.assertTrue(car_label(self.cars.get_car(a)).startswith("б/н —"))
        self.assertEqual(service.add_cars_to_working_order([a, b]), (2, 0))
        start = datetime.now() - timedelta(hours=1)
        service.permits.add_permit(IndividualPermit(None, a, start, start + timedelta(hours=2)))
        self.assertTrue(next(r for r in service.car_rows(None, "") if r.car_id == a).has_valid_individual_permit)

    def test_suffix_constraint_and_bulk_skip(self):
        a = self.cars.add_car(Car(None, None, "M", "L"))
        b = self.cars.add_car(Car(None, "0123", "M", "L"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.cars.add_car(Car(None, None, "M", "L", "A1"))
        self.assertEqual(self.cars.set_plate_suffix([a, b], "A1"), (1, 1))
        self.assertEqual(self.cars.get_car(a).plate_suffix, "")
        self.assertEqual(self.cars.get_car(b).plate_suffix, "A1")
        self.cars.update_car(Car(b, None, "M", "L"))
        self.assertIsNone(self.cars.get_car(b).license_plate)

    def test_dialog_checkbox_and_reenable(self):
        parent = QWidget()
        dialog = CarDialog(parent, models=["M"], locations=["L"], suffixes=["A1"])
        dialog.plate_input.setText("0123")
        dialog.suffix_input.setEditText("A1")
        dialog.model_input.setEditText("M")
        dialog.location_input.setEditText("L")
        dialog.no_plate_checkbox.setChecked(True)
        self.assertFalse(dialog.plate_input.isEnabled())
        self.assertFalse(dialog.suffix_input.isEnabled())
        self.assertEqual(dialog.get_car(), Car(None, None, "M", "L"))
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        dialog.no_plate_checkbox.setChecked(False)
        self.assertTrue(dialog.plate_input.isEnabled())
        self.assertEqual(dialog.get_car().full_license_plate, "0123 A1")
        edit = CarDialog(parent, Car(7, None, "M", "L"), models=["M"], locations=["L"])
        self.assertTrue(edit.no_plate_checkbox.isChecked())

    def test_migrate_previous_split_schema(self):
        self.db.close()
        self.path.unlink()
        with sqlite3.connect(self.path) as conn:
            conn.executescript("""
                CREATE TABLE cars (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_plate TEXT NOT NULL, model TEXT NOT NULL, location TEXT NOT NULL,
                    plate_suffix TEXT NOT NULL DEFAULT '', UNIQUE(license_plate, plate_suffix));
                CREATE TABLE individual_permits (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    car_id INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
                    start_date TEXT NOT NULL, end_date TEXT NOT NULL);
                CREATE TABLE plate_suffixes (name TEXT PRIMARY KEY NOT NULL);
                INSERT INTO plate_suffixes VALUES ('Z9');
                INSERT INTO cars VALUES (5, '0123', 'M', 'L', 'A1');
                INSERT INTO cars VALUES (20, '0999', 'M', 'L', '');
                DELETE FROM cars WHERE id = 20;
                INSERT INTO individual_permits VALUES (7, 5, '2026-01-01T00:00:00', '2026-01-02T00:00:00');
            """)
        self.db = DatabaseManager(self.path)
        self.cars = CarRepository(self.db)
        self.assertEqual(self.cars.get_car(5), Car(5, "0123", "M", "L", "A1"))
        self.assertEqual(self.db.fetch_one("SELECT car_id FROM individual_permits WHERE id=7")[0], 5)
        self.assertCountEqual(self.cars.list_plate_suffixes(), ["A1", "Z9"])
        self.assertGreater(self.cars.add_car(Car(None, None, "M", "L")), 20)
        self.assertEqual(self.db.fetch_all("PRAGMA foreign_key_check"), [])
        self.db.close()
        self.db = DatabaseManager(self.path)
        self.cars = CarRepository(self.db)
        self.assertEqual(self.cars.get_car(5).full_license_plate, "0123 A1")
