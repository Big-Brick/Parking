import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QDate, QItemSelectionModel, QTime
from PySide6.QtWidgets import QApplication, QDialog, QWidget
from parking_manager.database import DatabaseManager
from parking_manager.dialogs import PermitDialog
from parking_manager.models import Car, DailyOrderEntry, IndividualPermit
from parking_manager.service import ParkingService
from parking_manager.tabs import CarsTab


class CarShortcutsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        cache = patch.object(PermitDialog, "_last_created_dates", None)
        cache.start()
        self.addCleanup(cache.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(Path(self.tmp.name) / "parking.db")
        self.service = ParkingService(self.db)
        self.ids = [self.service.cars.add_car(Car(None, f"{i:04}", "M", "L"))
                    for i in range(1, 5)]
        self.day = date(2031, 2, 3)
        self.service.set_working_date(self.day)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def permit(self, car, start_day=None):
        start = datetime.combine(start_day or self.day, datetime.min.time())
        return self.service.permits.add_permit(
            IndividualPermit(None, car, start, start + timedelta(hours=12))
        )

    def test_bulk_uses_working_date_and_preserves_existing_entries(self):
        a, b, c, d = self.ids
        permit_a = self.permit(a)
        self.permit(b)
        self.permit(b)
        self.permit(c, self.day - timedelta(days=1))
        self.permit(d)
        order = self.service.daily.get_order(self.day)
        self.service.daily.add_entry(order.id, DailyOrderEntry(d))
        self.assertEqual(self.service.add_cars_to_working_order([a, b, c, d, a]), (3, 1))
        actual = {e.car_id: e.permit_id for e in self.service.daily.get_order(self.day).entries}
        self.assertEqual(actual, {a: permit_a, b: None, c: None, d: None})
        self.assertEqual(self.service.add_cars_to_working_order(self.ids), (0, 4))
        self.assertTrue(all(r.is_on_daily_list for r in self.service.car_rows(None, "")))
        self.service.set_working_date(self.day + timedelta(days=1))
        self.assertFalse(any(r.is_on_daily_list for r in self.service.car_rows(None, "")))

    def test_recreates_deleted_order_and_rolls_back_on_error(self):
        order = self.service.daily.get_order(self.day)
        self.service.daily.delete_order(order.id)
        with self.assertRaises(sqlite3.IntegrityError):
            self.service.add_cars_to_working_order([self.ids[0], 99999])
        self.assertIsNone(self.service.daily.get_order(self.day))
        self.assertEqual(self.service.add_cars_to_working_order(self.ids[:2]), (2, 0))

    def test_fixed_car_permit_dialog(self):
        parent = QWidget()
        cars = self.service.cars.list_cars()
        dialog = PermitDialog(parent, cars, fixed_car_id=self.ids[1])
        self.assertFalse(dialog.car_combo.isEnabled())
        self.assertEqual(dialog.get_permit().car_id, self.ids[1])

    def test_selection_buttons_and_shortcuts(self):
        tab = CarsTab(self.service)
        self.service.data_changed.connect(tab.refresh)
        self.assertFalse(tab.permit_button.isEnabled())
        self.assertFalse(tab.daily_order_button.isEnabled())
        select = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        tab.table.selectionModel().select(tab.model.index(0, 0), select)
        self.assertTrue(tab.permit_button.isEnabled())
        self.assertTrue(tab.daily_order_button.isEnabled())
        with patch.object(PermitDialog, "exec", return_value=QDialog.DialogCode.Accepted):
            tab.add_permit()
        permits = self.service.permits.list_permits()
        self.assertEqual(len(permits), 1)
        self.assertEqual(permits[0].car_id, self.ids[0])
        for row in (0, 1):
            tab.table.selectionModel().select(tab.model.index(row, 0), select)
        self.assertFalse(tab.permit_button.isEnabled())
        self.assertTrue(tab.daily_order_button.isEnabled())
        with patch("parking_manager.tabs.QMessageBox.information") as info:
            tab.add_to_daily_order()
        self.assertIn("added 2", info.call_args.args[2])
        self.assertEqual({e.car_id for e in self.service.daily.get_order(self.day).entries},
                         set(self.ids[:2]))
        self.assertEqual(tab.model.rows[0][5], True)
        self.assertEqual(tab.model.rows[1][5], True)

    def test_single_car_add_is_silent_but_duplicate_is_reported(self):
        tab = CarsTab(self.service)
        self.service.data_changed.connect(tab.refresh)
        select = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        tab.table.selectionModel().select(tab.model.index(0, 0), select)
        with patch("parking_manager.tabs.QMessageBox.information") as info:
            tab.add_to_daily_order()
            info.assert_not_called()
            self.assertTrue(tab.model.rows[0][5])
            tab.table.selectionModel().select(tab.model.index(0, 0), select)
            tab.add_to_daily_order()
            info.assert_called_once()
            self.assertIn("already listed 1", info.call_args.args[2])
        self.assertEqual([e.car_id for e in self.service.daily.get_order(self.day).entries],
                         [self.ids[0]])

    def test_fixed_car_permit_defaults_to_full_calendar_day(self):
        parent = QWidget()
        before = date.today()
        dialog = PermitDialog(parent, self.service.cars.list_cars(), fixed_car_id=self.ids[0])
        permit = dialog.get_permit()
        self.assertIn(permit.start_date.date(), (before, date.today()))
        self.assertEqual(permit.start_date.time(), datetime.min.time())
        self.assertEqual(permit.end_date.time(), datetime.min.time())
        self.assertEqual(permit.end_date.date(), permit.start_date.date() + timedelta(days=1))

    def test_new_permit_reuses_last_saved_dates_without_remembering_times(self):
        tab = CarsTab(self.service)
        select = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        tab.table.selectionModel().select(tab.model.index(0, 0), select)

        def accept_with_dates(dialog):
            dialog.start_input.setDate(QDate(2031, 2, 8))
            dialog.start_input.setTime(QTime(7, 30))
            dialog.end_input.setDate(QDate(2031, 2, 10))
            dialog.end_input.setTime(QTime(18, 15))
            return QDialog.DialogCode.Accepted

        with patch.object(PermitDialog, "exec", accept_with_dates):
            tab.add_permit()

        parent = QWidget()
        cars = self.service.cars.list_cars()
        dialog = PermitDialog(parent, cars, fixed_car_id=self.ids[1])
        permit = dialog.get_permit()
        self.assertEqual(permit.start_date, datetime(2031, 2, 8))
        self.assertEqual(permit.end_date, datetime(2031, 2, 10))
        dialog.start_input.setDate(QDate(2031, 2, 9))
        dialog.reject()

        saved = self.service.permits.list_permits()[0]
        edit = PermitDialog(parent, cars, saved)
        self.assertEqual(edit.get_permit(saved.id), saved)
        edit.start_input.setDate(QDate(2031, 2, 7))
        edit.accept()
        next_dialog = PermitDialog(parent, cars)
        self.assertEqual(next_dialog.get_permit().start_date.date(), date(2031, 2, 8))
        self.assertEqual(next_dialog.get_permit().end_date.date(), date(2031, 2, 10))
