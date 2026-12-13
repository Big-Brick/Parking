from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTableView, QVBoxLayout, QWidget,
)

from parking_manager.dialogs import CarDialog
from parking_manager.models import Car
from parking_manager.repositories import CarRepository
from parking_manager.table_models import SimpleTableModel


class BulkCarsDialog(QDialog):
    """Stage cars in memory; persist only on explicit Save all."""

    def __init__(self, parent: QWidget, repository: CarRepository) -> None:
        super().__init__(parent)
        self.repository = repository
        self.pending: list[Car] = []
        self.setWindowTitle("Bulk add cars")
        self.resize(760, 480)
        self.count_label = QLabel(self)
        self.table = QTableView(self)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table.doubleClicked.connect(lambda _index: self.edit_car())
        self.add_button = QPushButton("Add car", self)
        self.bulk_button = QPushButton("Add multiple cars", self)
        self.edit_button = QPushButton("Edit", self)
        self.remove_button = QPushButton("Remove", self)
        self.add_button.clicked.connect(lambda: self.add_cars(False))
        self.bulk_button.clicked.connect(lambda: self.add_cars(True))
        self.edit_button.clicked.connect(self.edit_car)
        self.remove_button.clicked.connect(self.remove_cars)
        actions = QHBoxLayout()
        for button in (self.add_button, self.bulk_button, self.edit_button, self.remove_button):
            actions.addWidget(button)
        actions.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText("Save all")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Review the entire list before writing anything to the database."))
        layout.addWidget(self.count_label)
        layout.addWidget(self.table)
        layout.addLayout(actions)
        layout.addWidget(buttons)
        self.refresh()

    def refresh(self) -> None:
        self.model = SimpleTableModel(
            ["#", "License plate", "Model", "Location"],
            [[i, car.full_license_plate, car.model, car.location]
             for i, car in enumerate(self.pending, 1)],
        )
        self.table.setModel(self.model)
        self.table.selectionModel().selectionChanged.connect(self.update_buttons)
        self.count_label.setText(f"Cars to add: {len(self.pending)}")
        self.save_button.setEnabled(bool(self.pending))
        self.update_buttons()

    def selected_rows(self) -> list[int]:
        return sorted(index.row() for index in self.table.selectionModel().selectedRows())

    def update_buttons(self, *_args) -> None:
        count = len(self.selected_rows())
        self.edit_button.setEnabled(count == 1)
        self.remove_button.setEnabled(count > 0)

    def car_dialog(self, car: Car | None = None, *, bulk: bool = False) -> CarDialog:
        # Values introduced during this session are available to later groups,
        # but only saved to the global vocabulary when the batch is committed.
        def choices(saved: list[str], staged: list[str]) -> list[str]:
            return sorted(set(saved + staged), key=lambda name: (name.casefold(), name))

        return CarDialog(
            self, car, bulk=bulk,
            models=choices(self.repository.list_models(), [c.model for c in self.pending]),
            locations=choices(self.repository.list_locations(), [c.location for c in self.pending]),
            suffixes=choices(self.repository.list_plate_suffixes(), [c.plate_suffix for c in self.pending if c.plate_suffix]),
        )

    def validate_batch(self, cars: list[Car]) -> None:
        existing = {(c.license_plate, c.plate_suffix) for c in self.repository.list_cars()
                    if c.license_plate is not None}
        seen = set()
        for car in cars:
            if car.license_plate is None:
                continue
            key = (car.license_plate, car.plate_suffix)
            if key in existing:
                raise ValueError(f"License plate already in database: {car.full_license_plate}")
            if key in seen:
                raise ValueError(f"Duplicate in pending list: {car.full_license_plate}")
            seen.add(key)

    def stage(self, cars: list[Car], replace_row: int | None = None) -> None:
        candidate = self.pending.copy()
        if replace_row is None:
            candidate.extend(cars)
        else:
            candidate[replace_row:replace_row + 1] = cars
        self.validate_batch(candidate)
        self.pending = candidate
        self.refresh()

    def add_cars(self, bulk: bool) -> None:
        dialog = self.car_dialog(bulk=bulk)
        # Keep entered values available for correction on conflict.
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.stage(dialog.get_cars())
                return
            except Exception as exc:
                QMessageBox.warning(self, "Cannot add cars", str(exc))

    def edit_car(self) -> None:
        rows = self.selected_rows()
        if len(rows) != 1:
            return
        row = rows[0]
        dialog = self.car_dialog(self.pending[row])
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.stage(dialog.get_cars(), replace_row=row)
                return
            except Exception as exc:
                QMessageBox.warning(self, "Cannot edit car", str(exc))

    def remove_cars(self) -> None:
        for row in reversed(self.selected_rows()):
            del self.pending[row]
        self.refresh()

    def accept(self) -> None:
        if not self.pending:
            return
        try:
            self.validate_batch(self.pending)
            self.repository.add_cars(self.pending)
        except Exception as exc:
            QMessageBox.critical(self, "Cannot save cars", str(exc))
            return
        super().accept()
