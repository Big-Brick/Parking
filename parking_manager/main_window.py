from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QDateEdit, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from parking_manager.daily_orders_tab import DailyOrdersTab
from parking_manager.locations_tab import LocationsTab
from parking_manager.service import ParkingService
from parking_manager.tabs import CarsTab, CrudTab


class MainWindow(QMainWindow):
    def __init__(self, service: ParkingService) -> None:
        super().__init__()
        self.service = service
        self.setWindowTitle("Parking Manager")
        self.resize(1100, 700)
        self.working_date_input = QDateEdit()
        self.working_date_input.setCalendarPopup(True)
        self.working_date_input.setKeyboardTracking(False)
        self.working_date_input.setDisplayFormat("yyyy-MM-dd")
        self.sync_working_date(service.working_date)
        self.working_date_input.dateChanged.connect(
            lambda day: self.select_working_date(day.toPython())
        )
        today_button = QPushButton("Today")
        today_button.clicked.connect(lambda: self.select_working_date(date.today()))
        date_row = QHBoxLayout()
        date_row.addWidget(QLabel("Working date:"))
        date_row.addWidget(self.working_date_input)
        date_row.addWidget(today_button)
        date_row.addStretch()

        self.cars_tab = CarsTab(service)
        self.locations_tab = LocationsTab(service)
        self.tabs: list[QWidget] = [
            self.cars_tab, CrudTab(service, "permits"), DailyOrdersTab(service),
            CrudTab(service, "events"), self.locations_tab,
        ]
        self.tab_widget = QTabWidget()
        for tab, title in zip(self.tabs, ["Cars", "Permits", "Daily Orders", "Parking Events", "Locations"]):
            self.tab_widget.addTab(tab, title)
        self.locations_tab.location_activated.connect(self.open_location)
        self.tab_widget.currentChanged.connect(self.refresh_visible_locations)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(date_row)
        layout.addWidget(self.tab_widget)
        self.setCentralWidget(central)
        service.working_date_changed.connect(self.sync_working_date)
        service.data_changed.connect(self.refresh_all)

    def open_location(self, location: str | None) -> None:
        self.cars_tab.show_location(location)
        self.tab_widget.setCurrentWidget(self.cars_tab)

    def refresh_visible_locations(self, index: int) -> None:
        if self.tab_widget.widget(index) is self.locations_tab:
            self.locations_tab.refresh()

    def select_working_date(self, day: date) -> None:
        try:
            self.service.set_working_date(day)
        except Exception as exc:
            self.sync_working_date(self.service.working_date)
            QMessageBox.critical(self, "Error", str(exc))

    def sync_working_date(self, day: date) -> None:
        self.working_date_input.blockSignals(True)
        self.working_date_input.setDate(QDate(day.year, day.month, day.day))
        self.working_date_input.blockSignals(False)

    def refresh_all(self) -> None:
        for tab in self.tabs:
            tab.refresh()  # type: ignore[attr-defined]
