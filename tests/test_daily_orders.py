import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from parking_manager.database import DatabaseManager
from parking_manager.models import Car, DailyOrder, DailyOrderEntry, IndividualPermit
from parking_manager.repositories import DailyOrderRepository, CarRepository, PermitRepository
from parking_manager.service import ParkingService
from parking_manager.main_window import MainWindow


class DailyOrdersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "parking.db"
        self.db = DatabaseManager(self.path)
        self.daily = DailyOrderRepository(self.db)
        self.cars = CarRepository(self.db)
        self.car = self.cars.add_car(Car(None, "TEST-1", "Car", "A"))
        self.other = self.cars.add_car(Car(None, "TEST-2", "Car", "B"))
        self.day = date(2026, 1, 1)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_unique_order_and_entries(self):
        order = self.daily.ensure_order(self.day)
        self.assertEqual(order.id, self.daily.ensure_order(self.day).id)
        self.assertEqual(order.entries, [])
        with self.assertRaises(sqlite3.IntegrityError):
            self.daily.add_order(DailyOrder(None, self.day))
        self.daily.add_entry(order.id, DailyOrderEntry(self.car))
        with self.assertRaises(sqlite3.IntegrityError):
            self.daily.add_entry(order.id, DailyOrderEntry(self.car))
        self.daily.delete_order(order.id)
        self.assertIsNone(self.daily.get_order(self.day))
        self.assertEqual(self.db.fetch_all("SELECT * FROM daily_order_entries"), [])

    def test_permit_matching_and_deletion(self):
        permits = PermitRepository(self.db)
        now = datetime.now()
        permit = permits.add_permit(IndividualPermit(None, self.car, now, now + timedelta(days=1)))
        order = self.daily.ensure_order(self.day)
        with self.assertRaises(sqlite3.IntegrityError):
            self.daily.add_entry(order.id, DailyOrderEntry(self.other, permit))
        self.daily.add_entry(order.id, DailyOrderEntry(self.car, permit))
        with self.assertRaises(sqlite3.IntegrityError):
            permits.update_permit(IndividualPermit(permit, self.other, now, now + timedelta(days=1)))
        permits.delete_permit(permit)
        self.assertEqual(self.daily.get_order(self.day).entries, [DailyOrderEntry(self.car)])

    def test_global_date_and_ui(self):
        service = ParkingService(self.db)
        self.assertIsNotNone(service.daily.get_order(date.today()))
        window = MainWindow(service)
        try:
            from PySide6.QtCore import QDate
            now = datetime.now()
            service.permits.add_permit(IndividualPermit(None, self.car, now - timedelta(hours=1), now + timedelta(hours=1)))
            window.working_date_input.setDate(QDate(2026, 1, 1))
            self.assertEqual(service.working_date, self.day)
            self.assertEqual(window.tabs[2].order.order_date, self.day)
            order = service.daily.get_order(self.day)
            service.daily.add_entry(order.id, DailyOrderEntry(self.car))
            service.data_changed.emit()
            row = next(r for r in service.car_rows(None, "") if r.car_id == self.car)
            self.assertTrue(row.is_on_daily_list)
            self.assertTrue(row.has_valid_individual_permit)
            tomorrow = self.day + timedelta(days=1)
            service.set_working_date(tomorrow)
            self.assertEqual(window.working_date_input.date().toPython(), tomorrow)
            self.assertEqual(window.tabs[2].order.order_date, tomorrow)
            row = next(r for r in service.car_rows(None, "") if r.car_id == self.car)
            self.assertFalse(row.is_on_daily_list)
            self.assertTrue(row.has_valid_individual_permit)
            orders_tab = window.tabs[2]
            index = next(i for i, o in enumerate(orders_tab.orders) if o.order_date == self.day)
            orders_tab.order_table.selectRow(index)
            self.assertEqual(service.working_date, self.day)
        finally:
            window.close()

    def test_migration(self):
        self.db.execute("CREATE TABLE daily_car_list (id INTEGER PRIMARY KEY, car_id INTEGER, permit_id INTEGER, list_date TEXT)")
        self.db.execute("INSERT INTO daily_car_list VALUES (1, ?, NULL, ?)", (self.car, self.day.isoformat()))
        self.db.execute("INSERT INTO daily_car_list VALUES (2, ?, NULL, ?)", (self.car, self.day.isoformat()))
        self.db.execute("INSERT INTO daily_car_list VALUES (3, ?, NULL, ?)", (self.other, "2026-01-02"))
        self.db.migrate_daily_orders()
        self.assertEqual(self.daily.get_order(self.day).entries, [DailyOrderEntry(self.car)])
        self.assertEqual(self.daily.get_order(date(2026, 1, 2)).entries, [DailyOrderEntry(self.other)])
        self.db.migrate_daily_orders()
        self.assertEqual(len(self.daily.list_orders()), 2)

    def test_conflicting_migration_preserves_rows(self):
        self.db.execute("CREATE TABLE daily_car_list (id INTEGER PRIMARY KEY, car_id INTEGER, permit_id INTEGER, list_date TEXT)")
        now = datetime.now()
        permit = PermitRepository(self.db).add_permit(IndividualPermit(None, self.car, now, now))
        self.db.execute("INSERT INTO daily_car_list VALUES (1, ?, NULL, ?)", (self.car, self.day.isoformat()))
        self.db.execute("INSERT INTO daily_car_list VALUES (2, ?, ?, ?)", (self.car, permit, self.day.isoformat()))
        with self.assertRaises(ValueError):
            self.db.migrate_daily_orders()
        self.assertEqual(len(self.db.fetch_all("SELECT * FROM daily_car_list")), 2)
        self.assertEqual(self.daily.list_orders(), [])
