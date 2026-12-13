import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from parking_manager.database import DatabaseManager
from parking_manager.main_window import MainWindow
from parking_manager.models import Car, IndividualPermit
from parking_manager.service import ParkingService


class LocationsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(Path(self.tmp.name) / "parking.db")
        self.service = ParkingService(self.db)
        cars = self.service.cars
        self.a = cars.add_car(Car(None, "0001", "M", "A"))
        self.b = cars.add_car(Car(None, None, "M", "A"))
        self.c = cars.add_car(Car(None, "0003", "M", "B"))
        empty = cars.add_car(Car(None, "0004", "M", "Empty"))
        cars.delete_car(empty)
        self.day = date(2031, 2, 3)
        self.service.set_working_date(self.day)
        self.service.add_cars_to_working_order([self.a, self.c])
        now = datetime.now()
        for _ in range(2):
            self.service.permits.add_permit(
                IndividualPermit(None, self.a, now - timedelta(hours=1), now + timedelta(hours=1))
            )
        self.service.permits.add_permit(
            IndividualPermit(None, self.c, now - timedelta(days=2), now - timedelta(days=1))
        )

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_summary_counts_cars_not_permits_and_includes_empty_locations(self):
        rows = self.service.location_summaries()
        self.assertEqual([(r.location, r.total, r.daily_order, r.valid_permit) for r in rows],
                         [("A", 2, 1, 1), ("B", 1, 1, 0), ("Empty", 0, 0, 0)])

    def test_working_date_and_data_changes_refresh_summary(self):
        window = MainWindow(self.service)
        try:
            tab = window.locations_tab
            self.assertEqual(tab.model.rows[-1], ["Total", 3, 2, 1])
            self.service.set_working_date(self.day + timedelta(days=1))
            self.assertEqual(tab.model.rows[-1], ["Total", 3, 0, 1])
            self.service.cars.update_car(Car(self.c, "0003", "M", "A"))
            self.service.data_changed.emit()
            self.assertEqual(tab.model.rows[0], ["A", 3, 0, 1])
            self.assertEqual(tab.model.rows[1], ["B", 0, 0, 0])
        finally:
            window.close()

    def test_double_click_drill_down_and_total(self):
        window = MainWindow(self.service)
        try:
            locations = window.locations_tab
            cars = window.cars_tab
            window.tab_widget.setCurrentWidget(locations)
            cars.search_input.setText("no match")
            locations.table.doubleClicked.emit(locations.model.index(0, 0))
            self.assertIs(window.tab_widget.currentWidget(), cars)
            self.assertEqual(cars.location_filter.currentData(), "A")
            self.assertEqual(cars.search_input.text(), "")
            self.assertCountEqual(cars.model.row_ids, [self.a, self.b])
            locations.table.doubleClicked.emit(locations.model.index(2, 0))
            self.assertEqual(cars.location_filter.currentData(), "Empty")
            self.assertEqual(cars.model.rowCount(), 0)
            locations.table.doubleClicked.emit(locations.model.index(3, 0))
            self.assertIsNone(cars.location_filter.currentData())
            self.assertEqual(cars.model.rowCount(), 3)
        finally:
            window.close()

    def test_empty_database_has_zero_total(self):
        for car in self.service.cars.list_cars():
            self.service.cars.delete_car(car.id)
        window = MainWindow(self.service)
        try:
            self.assertEqual(window.locations_tab.model.rows[-1], ["Total", 0, 0, 0])
        finally:
            window.close()
