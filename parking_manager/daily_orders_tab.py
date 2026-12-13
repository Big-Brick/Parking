from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtWidgets import (
    QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QMessageBox, QPushButton, QSplitter, QTableView, QVBoxLayout, QWidget,
)

from parking_manager.dialogs import DailyOrderEntryDialog
from parking_manager.models import DailyOrder, DailyOrderEntry, car_label
from parking_manager.service import ParkingService
from parking_manager.table_models import SimpleTableModel
from parking_manager.tabs import BaseTab


class DailyOrdersTab(BaseTab):
    def __init__(self, service: ParkingService) -> None:
        super().__init__(service)
        self.order_table = QTableView()
        self.entry_table = QTableView()
        for table in (self.order_table, self.entry_table):
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.summary = QLabel()
        self.add_button = QPushButton("Add car")
        self.edit_button = QPushButton("Edit car entry")
        self.remove_button = QPushButton("Remove car")
        self.change_date_button = QPushButton("Change order date")
        self.delete_button = QPushButton("Delete order")
        self.create_button = QPushButton("Create order")
        self.copy_button = QPushButton("Copy cars from previous order")
        self.add_button.clicked.connect(lambda: self.edit_entry(False))
        self.edit_button.clicked.connect(lambda: self.edit_entry(True))
        self.remove_button.clicked.connect(self.remove_entry)
        self.change_date_button.clicked.connect(self.change_date)
        self.delete_button.clicked.connect(self.delete_order)
        self.create_button.clicked.connect(lambda: self.service.set_working_date(self.service.working_date))
        self.copy_button.clicked.connect(self.copy_previous)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(QLabel("Daily orders"))
        left_layout.addWidget(self.order_table)
        left_layout.addWidget(self.change_date_button)
        left_layout.addWidget(self.delete_button)
        left_layout.addWidget(self.create_button)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.addWidget(self.summary)
        right_layout.addWidget(self.entry_table)
        row = QHBoxLayout()
        for button in (self.add_button, self.edit_button, self.remove_button):
            row.addWidget(button)
        right_layout.addLayout(row)
        right_layout.addWidget(self.copy_button)
        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 2)
        layout = QVBoxLayout(self)
        layout.addWidget(splitter)
        self.refresh()

    def refresh(self) -> None:
        orders = self.service.daily.list_orders()
        self.orders = orders
        self.order = next((o for o in orders if o.order_date == self.service.working_date), None)
        order_rows = [[o.order_date, len(o.entries)] for o in orders]
        # Keep the model/selection alive when switching between existing orders.
        # Replacing the selection model inside its own signal is unsafe in Qt.
        if not hasattr(self, "order_model") or self.order_model.rows != order_rows:
            self.order_model = SimpleTableModel(["Date", "Cars"], order_rows)
            self.order_table.setModel(self.order_model)
            self.order_table.selectionModel().selectionChanged.connect(self.select_order)
        selection = self.order_table.selectionModel()
        was_blocked = selection.blockSignals(True)
        if self.order is not None:
            self.order_table.selectRow(orders.index(self.order))
        else:
            self.order_table.clearSelection()
        selection.blockSignals(was_blocked)
        cars = {c.id: c for c in self.service.cars.list_cars()}
        entries = self.order.entries if self.order is not None else []
        entries = sorted(entries, key=lambda e: cars[e.car_id].full_license_plate.lower())
        self.entry_model = SimpleTableModel(
            ["Car", "Permit"],
            [[car_label(cars[e.car_id]), e.permit_id if e.permit_id is not None else ""] for e in entries],
            [e.car_id for e in entries],
        )
        self.entry_table.setModel(self.entry_model)
        day = self.service.working_date.isoformat()
        self.summary.setText(f"{day} — {len(entries)} cars" if self.order else f"{day} — no order")
        for button in (self.add_button, self.edit_button, self.remove_button,
                       self.change_date_button, self.delete_button):
            button.setEnabled(self.order is not None)
        self.create_button.setEnabled(self.order is None)
        self.copy_button.setEnabled(
            self.order is not None and not entries and any(o.order_date < self.service.working_date for o in orders)
        )

    def select_order(self, *_args) -> None:
        rows = self.order_table.selectionModel().selectedRows()
        if rows:
            day = self.orders[rows[0].row()].order_date
            if day != self.service.working_date:
                self.service.set_working_date(day)

    def edit_entry(self, editing: bool) -> None:
        order = self.order
        if order is None or order.id is None:
            return
        old_id = self.selected_id(self.entry_table, self.entry_model) if editing else None
        if editing and old_id is None:
            return
        entry = next((e for e in order.entries if e.car_id == old_id), None)
        dialog = DailyOrderEntryDialog(
            self, self.service.cars.list_cars(), self.service.permits.list_permits(),
            order.order_date, order.entries, entry,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            if old_id is None:
                self.service.daily.add_entry(order.id, dialog.get_entry())
            else:
                self.service.daily.update_entry(order.id, old_id, dialog.get_entry())
            self.service.data_changed.emit()
        except Exception as exc:
            self.show_error(exc)

    def remove_entry(self) -> None:
        car_id = self.selected_id(self.entry_table, self.entry_model)
        if self.order is None or self.order.id is None or car_id is None:
            return
        try:
            self.service.daily.delete_entry(self.order.id, car_id)
            self.service.data_changed.emit()
        except Exception as exc:
            self.show_error(exc)

    def change_date(self) -> None:
        if self.order is None or self.order.id is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Change order date")
        layout = QFormLayout(dialog)
        day = self.order.order_date
        date_input = QDateEdit(QDate(day.year, day.month, day.day))
        date_input.setCalendarPopup(True)
        layout.addRow("New date", date_input)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                new_day = date_input.date().toPython()
                self.service.daily.change_date(self.order.id, new_day)
                self.service.set_working_date(new_day)
            except Exception as exc:
                self.show_error(exc)

    def delete_order(self) -> None:
        if self.order is None or self.order.id is None:
            return
        if QMessageBox.question(self, "Delete order", "Delete this order and all its entries?") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.service.daily.delete_order(self.order.id)
            # Do not immediately recreate an explicitly deleted order.
            # Selecting this date again (or clicking Create order) restores an empty one.
            self.service.data_changed.emit()
        except Exception as exc:
            self.show_error(exc)

    def copy_previous(self) -> None:
        if self.order is None or self.order.id is None or self.order.entries:
            return
        previous = next((o for o in self.orders if o.order_date < self.order.order_date), None)
        if previous is None:
            return
        # Carry over car membership only; select a permit if exactly one overlaps the new date.
        permits = self.service.permits.list_permits()
        day = self.order.order_date
        entries = []
        for entry in previous.entries:
            valid = [p for p in permits if p.car_id == entry.car_id
                     and p.start_date.date() <= day <= p.end_date.date()]
            entries.append(DailyOrderEntry(entry.car_id, valid[0].id if len(valid) == 1 else None))
        try:
            self.service.daily.add_entries(self.order.id, entries)
            self.service.data_changed.emit()
        except Exception as exc:
            self.show_error(exc)
