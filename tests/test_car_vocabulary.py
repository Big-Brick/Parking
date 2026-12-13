import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget
from parking_manager.database import DatabaseManager
from parking_manager.dialogs import CarDialog
from parking_manager.models import Car
from parking_manager.repositories import CarRepository
from parking_manager.widgets import FilterableComboBox


class CarVocabularyTests(unittest.TestCase):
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

    def test_remember_after_edit_delete_and_reopen(self):
        car_id = self.cars.add_car(Car(None, "TEST-1", "Ford Ranger", "Depot A"))
        self.cars.update_car(Car(car_id, "TEST-1", "Toyota Hilux", "Depot B"))
        self.cars.delete_car(car_id)
        self.db.close()
        self.db = DatabaseManager(self.path)
        self.cars = CarRepository(self.db)
        self.assertEqual(self.cars.list_models(), ["Ford Ranger", "Toyota Hilux"])
        self.assertEqual(self.cars.list_locations(), ["Depot A", "Depot B"])

    def test_backfill_existing_database(self):
        self.db.connection.executescript("""
            DROP TRIGGER remember_car_values_insert;
            DROP TRIGGER remember_car_values_update;
            DROP TABLE car_models;
            DROP TABLE car_locations;
            INSERT INTO cars (license_plate, model, location)
            VALUES ('OLD-1', 'Old model', 'Old location'),
                   ('OLD-2', 'Old model', 'Old location');
        """)
        self.db.close()
        self.db = DatabaseManager(self.path)
        self.cars = CarRepository(self.db)
        self.assertEqual(self.cars.list_models(), ["Old model"])
        self.assertEqual(self.cars.list_locations(), ["Old location"])

    def test_failed_save_does_not_remember_values(self):
        self.cars.add_car(Car(None, "TEST-1", "Existing", "Depot A"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.cars.add_car(Car(None, "TEST-1", "Unsaved", "Depot B"))
        self.assertEqual(self.cars.list_models(), ["Existing"])
        self.assertEqual(self.cars.list_locations(), ["Depot A"])

    def test_combobox_substring_and_new_value(self):
        combo = FilterableComboBox(["Ford Ranger", "Toyota Hilux", "Range Rover"])
        self.assertTrue(combo.isEditable())
        self.assertEqual(combo.currentText(), "")
        completer = combo.completer()
        completer.setCompletionPrefix("aNg")
        model = completer.completionModel()
        matches = [model.index(i, 0).data() for i in range(model.rowCount())]
        self.assertCountEqual(matches, ["Ford Ranger", "Range Rover"])
        combo.setEditText("New model")
        self.assertEqual(combo.currentText(), "New model")
        self.assertEqual(combo.count(), 3)

    def test_dialog_values_and_cancel(self):
        parent = QWidget()
        self.cars.add_car(Car(None, "TEST-1", "Ford Ranger", "Depot A"))
        dialog = CarDialog(parent, models=self.cars.list_models(),
                           locations=self.cars.list_locations())
        dialog.plate_input.setText("TEST-2")
        dialog.model_input.setEditText("  Toyota Hilux  ")
        dialog.location_input.setEditText("Depot B")
        self.assertEqual(dialog.get_car(), Car(None, "TEST-2", "Toyota Hilux", "Depot B"))
        dialog.reject()
        self.assertEqual(self.cars.list_models(), ["Ford Ranger"])
        self.assertEqual(self.cars.list_locations(), ["Depot A"])
        edit = CarDialog(parent, self.cars.list_cars()[0],
                         models=self.cars.list_models(), locations=self.cars.list_locations())
        self.assertEqual(edit.model_input.currentText(), "Ford Ranger")
        self.assertEqual(edit.location_input.currentText(), "Depot A")
