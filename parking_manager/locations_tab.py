from __future__ import annotations

from PySide6.QtCore import QModelIndex, QTimer, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHeaderView, QLabel, QTableView, QVBoxLayout

from parking_manager.service import ParkingService
from parking_manager.table_models import SimpleTableModel
from parking_manager.tabs import BaseTab


class LocationsModel(SimpleTableModel):
    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if index.isValid():
            if role == Qt.ItemDataRole.FontRole and index.row() == self.rowCount() - 1:
                font = QFont()
                font.setBold(True)
                return font
            if role == Qt.ItemDataRole.TextAlignmentRole and index.column() > 0:
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return super().data(index, role)


class LocationsTab(BaseTab):
    location_activated = Signal(object)

    def __init__(self, service: ParkingService) -> None:
        super().__init__(service)
        self.description = QLabel()
        self.table = QTableView()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.doubleClicked.connect(self.activate_location)
        layout = QVBoxLayout(self)
        layout.addWidget(self.description)
        layout.addWidget(self.table)
        layout.addWidget(QLabel("Double-click a location to see its cars; Total opens all cars."))

        self.model = LocationsModel(["Location", "Total", "Daily order", "Valid permit"], [])
        self.table.setModel(self.model)
        self.locations: list[str] = []
        # Permit validity can change without a database edit. Refresh only this
        # summary while visible, without resetting selections on other tabs.
        self.timer = QTimer(self)
        self.timer.setInterval(30000)
        self.timer.timeout.connect(self.refresh_if_visible)
        self.timer.start()
        self.refresh()

    def refresh_if_visible(self) -> None:
        if self.isVisible():
            self.refresh()

    def refresh(self) -> None:
        summaries = self.service.location_summaries()
        locations = [row.location for row in summaries]
        rows = [[r.location, r.total, r.daily_order, r.valid_permit] for r in summaries]
        rows.append(["Total", sum(r.total for r in summaries),
                     sum(r.daily_order for r in summaries), sum(r.valid_permit for r in summaries)])
        self.description.setText(
            f"Assigned cars | Daily order: {self.service.working_date.isoformat()} | "
            "Permit validity: current time"
        )
        if self.model.rows != rows or self.locations != locations:
            self.locations = locations
            self.model.beginResetModel()
            self.model.rows = rows
            self.model.endResetModel()

    def activate_location(self, index: QModelIndex) -> None:
        if not index.isValid() or not 0 <= index.row() <= len(self.locations):
            return
        location = self.locations[index.row()] if index.row() < len(self.locations) else None
        self.location_activated.emit(location)
