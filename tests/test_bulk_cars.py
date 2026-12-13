import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QDialog, QWidget
from parking_manager.bulk_cars_dialog import BulkCarsDialog
from parking_manager.database import DatabaseManager
from parking_manager.dialogs import CarDialog
from parking_manager.models import Car
from parking_manager.repositories import CarRepository


class BulkCarsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(Path(self.tmp.name) / "parking.db")
        self.cars = CarRepository(self.db)
        self.parent = QWidget()

    def tearDown(self):
        self.parent.close()
        self.db.close()
        self.tmp.cleanup()

    def test_bulk_dialog_parses_numbers_and_shared_fields(self):
        dialog = CarDialog(self.parent, models=[], locations=[], bulk=True)
        dialog.plate_input.setPlainText("0001, 0002; 0003\n0004")
        dialog.suffix_input.setEditText("A1")
        dialog.model_input.setEditText("M")
        dialog.location_input.setEditText("L")
        self.assertEqual(dialog.bulk_count_label.text(), "Cars to add: 4")
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(dialog.get_cars(), [Car(None, f"{i:04}", "M", "L", "A1") for i in range(1, 5)])

    def test_bulk_unnumbered_quantity(self):
        dialog = CarDialog(self.parent, models=[], locations=[], bulk=True)
        dialog.no_plate_checkbox.setChecked(True)
        dialog.no_plate_count.setValue(3)
        dialog.model_input.setEditText("M")
        dialog.location_input.setEditText("L")
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(dialog.get_cars(), [Car(None, None, "M", "L")] * 3)

    def test_staging_cancel_and_vocabulary(self):
        dialog = BulkCarsDialog(self.parent, self.cars)
        dialog.stage([Car(None, "0001", "New model", "New location", "A1")])
        self.assertEqual(dialog.count_label.text(), "Cars to add: 1")
        self.assertEqual(self.cars.list_cars(), [])
        self.assertEqual(self.cars.list_models(), [])
        next_dialog = dialog.car_dialog(bulk=True)
        self.assertGreaterEqual(next_dialog.model_input.findText("New model"), 0)
        self.assertGreaterEqual(next_dialog.suffix_input.findText("A1"), 0)
        dialog.reject()
        self.assertEqual(self.cars.list_cars(), [])

    def test_edit_remove_and_save_fifty(self):
        dialog = BulkCarsDialog(self.parent, self.cars)
        dialog.stage([Car(None, f"{i:04}", "M", "L") for i in range(1, 52)])
        dialog.table.selectRow(50)
        dialog.remove_cars()
        dialog.stage([Car(None, "0001", "Edited", "L")], replace_row=0)
        self.assertEqual(dialog.count_label.text(), "Cars to add: 50")
        self.assertEqual(self.cars.list_cars(), [])
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(len(self.cars.list_cars()), 50)
        self.assertEqual(self.cars.list_cars()[0].model, "Edited")

    def test_duplicate_rejected_and_transaction_rolls_back(self):
        self.cars.add_car(Car(None, "0001", "M", "L"))
        dialog = BulkCarsDialog(self.parent, self.cars)
        dialog.stage([Car(None, "0002", "M", "L")])
        with self.assertRaises(ValueError):
            dialog.stage([Car(None, "0001", "M", "L")])
        with self.assertRaises(ValueError):
            dialog.stage([Car(None, "0002", "M", "L")])
        self.assertEqual(len(dialog.pending), 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.cars.add_cars([Car(None, "0003", "Unsaved", "L"), Car(None, "0001", "M", "L")])
        self.assertEqual(len(self.cars.list_cars()), 1)
        self.assertNotIn("Unsaved", self.cars.list_models())
        self.cars.add_car(Car(None, "0002", "M", "L"))
        with patch("parking_manager.bulk_cars_dialog.QMessageBox.critical"):
            dialog.accept()
        self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(len(dialog.pending), 1)

    def test_bulk_arbitrary_formats_with_embedded_spaces(self):
        dialog = CarDialog(self.parent, models=[], locations=[], bulk=True)
        dialog.one_per_line.setChecked(True)
        dialog.plate_input.setPlainText("AA 1234 BC\nX-987654\n123\n")
        dialog.suffix_input.setEditText("XYZ")
        dialog.model_input.setEditText("M")
        dialog.location_input.setEditText("L")
        self.assertEqual(dialog.bulk_count_label.text(), "Cars to add: 3")
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertEqual([c.license_plate for c in dialog.get_cars()], ["AA 1234 BC", "X-987654", "123"])
        self.assertTrue(all(c.plate_suffix == "XYZ" for c in dialog.get_cars()))
