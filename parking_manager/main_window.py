from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QDateEdit, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from parking_manager.daily_orders_tab import DailyOrdersTab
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

        self.tabs: list[QWidget] = [
            CarsTab(service), CrudTab(service, "permits"), DailyOrdersTab(service), CrudTab(service, "events"),
        ]
        tab_widget = QTabWidget()
        for tab, title in zip(self.tabs, ["Cars", "Permits", "Daily Orders", "Parking Events"]):
            tab_widget.addTab(tab, title)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(date_row)
        layout.addWidget(tab_widget)
        self.setCentralWidget(central)
        service.working_date_changed.connect(self.sync_working_date)
        service.data_changed.connect(self.refresh_all)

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
