import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QApplication, QDialog, QWidget
from parking_manager.database import DatabaseManager
from parking_manager.dialogs import CarDialog, PlateSuffixDialog
from parking_manager.models import Car, car_label
from parking_manager.repositories import CarRepository
from parking_manager.service import ParkingService
from parking_manager.tabs import CarsTab


class LicensePlateTests(unittest.TestCase):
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

    def test_legacy_migration_preserves_text_ids_and_foreign_keys(self):
        self.db.close()
        self.path.unlink()
        with sqlite3.connect(self.path) as old:
            old.executescript("""
                PRAGMA foreign_keys = ON;
                CREATE TABLE cars (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_plate TEXT NOT NULL UNIQUE, model TEXT NOT NULL, location TEXT NOT NULL);
                CREATE TABLE parking_events (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    car_id INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
                    event_type TEXT NOT NULL, timestamp TEXT NOT NULL);
                CREATE TABLE individual_permits (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    car_id INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
                    start_date TEXT NOT NULL, end_date TEXT NOT NULL);
                CREATE TABLE daily_car_list (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    car_id INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
                    permit_id INTEGER REFERENCES individual_permits(id) ON DELETE SET NULL,
                    list_date TEXT NOT NULL);
                INSERT INTO cars VALUES (5, ' 0123 X4 ', 'Model', 'Depot');
                INSERT INTO cars VALUES (20, 'deleted', 'Model', 'Depot');
                DELETE FROM cars WHERE id = 20;
                INSERT INTO individual_permits VALUES (7, 5, '2026-01-01T00:00:00', '2026-01-02T00:00:00');
                INSERT INTO daily_car_list VALUES (8, 5, 7, '2026-01-01');
                INSERT INTO parking_events VALUES (9, 5, 'entering', '2026-01-01T00:00:00');
            """)
        self.db = DatabaseManager(self.path)
        self.cars = CarRepository(self.db)
        self.assertEqual(self.cars.get_car(5), Car(5, " 0123 X4 ", "Model", "Depot"))
        self.assertEqual(self.db.fetch_one("SELECT car_id FROM parking_events WHERE id=9")[0], 5)
        self.assertEqual(self.db.fetch_one("SELECT car_id FROM individual_permits WHERE id=7")[0], 5)
        self.assertEqual(self.db.fetch_one("SELECT car_id FROM daily_order_entries")[0], 5)
        self.assertEqual(self.db.fetch_all("PRAGMA foreign_key_check"), [])
        self.assertEqual(self.db.fetch_one("PRAGMA foreign_keys")[0], 1)
        new_id = self.cars.add_car(Car(None, " 0123 X4 ", "Model", "Depot", "A1"))
        self.assertGreater(new_id, 20)
        self.db.close()
        self.db = DatabaseManager(self.path)
        self.cars = CarRepository(self.db)
        self.assertEqual(self.cars.get_car(5).license_plate, " 0123 X4 ")

    def test_bulk_suffix_and_atomic_collision(self):
        a = self.cars.add_car(Car(None, "0123", "M", "L"))
        b = self.cars.add_car(Car(None, "0124", "N", "L"))
        c = self.cars.add_car(Car(None, "0124", "O", "L", "A1"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.cars.set_plate_suffix([a, b], "A1")
        self.assertEqual(self.cars.get_car(a).plate_suffix, "")
        self.assertEqual(self.cars.get_car(b).plate_suffix, "")
        self.cars.set_plate_suffix([a, b], "Б2")
        self.assertEqual(self.cars.get_car(a), Car(a, "0123", "M", "L", "Б2"))
        self.assertEqual(self.cars.get_car(b).plate_suffix, "Б2")
        with self.assertRaises(sqlite3.IntegrityError):
            self.cars.add_car(Car(None, "0123", "X", "Y", "Б2"))
        self.cars.set_plate_suffix([a, b], "")
        self.cars.delete_car(c)
        self.assertCountEqual(self.cars.list_plate_suffixes(), ["A1", "Б2"])

    def test_full_plate_search_and_labels(self):
        service = ParkingService(self.db)
        a = self.cars.add_car(Car(None, "0123", "M", "L", "А1"))
        self.cars.add_car(Car(None, "0123", "M", "L", "Б2"))
        self.assertEqual([r.car_id for r in service.car_rows(None, "23 а1")], [a])
        self.assertEqual(service.car_rows(None, "А1")[0].license_plate, "0123 А1")
        self.assertTrue(car_label(self.cars.get_car(a)).startswith("0123 А1 —"))

    def test_dialog_and_multi_selection(self):
        service = ParkingService(self.db)
        a = self.cars.add_car(Car(None, "0123", "M", "L", "A1"))
        b = self.cars.add_car(Car(None, "0124", "M", "L"))
        parent = QWidget()
        dialog = CarDialog(parent, self.cars.get_car(a), models=["M"], locations=["L"], suffixes=["A1"])
        self.assertEqual(dialog.plate_input.text(), "0123")
        self.assertEqual(dialog.suffix_input.currentText(), "A1")
        dialog.suffix_input.setEditText("Б2")
        self.assertEqual(dialog.get_car(a).full_license_plate, "0123 Б2")
        tab = CarsTab(service)
        selection = tab.table.selectionModel()
        for row in range(2):
            selection.select(tab.model.index(row, 0),
                             QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
        self.assertCountEqual(tab.selected_car_ids(), [a, b])
        self.assertTrue(tab.suffix_button.isEnabled())
        self.assertFalse(tab.edit_button.isEnabled())
        self.assertFalse(tab.delete_button.isEnabled())

    def test_arbitrary_plate_and_suffix_formats(self):
        parent = QWidget()
        dialog = CarDialog(parent, models=["M"], locations=["L"])
        dialog.plate_input.setText("AA 12345-BC")
        dialog.model_input.setEditText("M")
        dialog.location_input.setEditText("L")
        dialog.suffix_input.setEditText("22 XYZ")
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        car = dialog.get_car()
        self.assertEqual(car.full_license_plate, "AA 12345-BC 22 XYZ")
        car_id = self.cars.add_car(car)
        suffix = PlateSuffixDialog(parent, [], 1)
        suffix.suffix_input.setEditText("ABC-999")
        suffix.accept()
        self.assertEqual(suffix.result(), QDialog.DialogCode.Accepted)
        self.cars.set_plate_suffix([car_id], suffix.get_suffix())
        self.assertEqual(self.cars.get_car(car_id).full_license_plate, "AA 12345-BC ABC-999")
