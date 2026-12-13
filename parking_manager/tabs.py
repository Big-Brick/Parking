from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableView, QVBoxLayout, QWidget

from parking_manager.bulk_cars_dialog import BulkCarsDialog
from parking_manager.delegates import ButtonDelegate, StatusDotDelegate
from parking_manager.dialogs import CarDialog, ParkingEventDialog, PermitDialog, PlateSuffixDialog
from parking_manager.models import ALL_LOCATIONS, car_label
from parking_manager.service import ParkingService
from parking_manager.table_models import CarsModel, SimpleTableModel


class BaseTab(QWidget):
    def __init__(self, service: ParkingService) -> None:
        super().__init__()
        self.service = service

    def selected_id(self, view: QTableView, model: SimpleTableModel) -> int | None:
        indexes = view.selectionModel().selectedRows()
        if not indexes:
            return None
        row = indexes[0].row()
        if model.row_ids:
            return model.row_ids[row]
        return int(model.rows[row][0])

    def show_error(self, exc: Exception) -> None:
        QMessageBox.critical(self, "Error", str(exc))


class CarsTab(BaseTab):
    def __init__(self, service: ParkingService) -> None:
        super().__init__(service)
        self.location_filter = QComboBox()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search license plate...")
        self.table = QTableView()
        self.model = CarsModel([])
        self.enter_delegate = ButtonDelegate("Enter", "entering", self)
        self.leave_delegate = ButtonDelegate("Leave", "leaving", self)
        self.enter_delegate.clicked.connect(self.log_car_event)
        self.leave_delegate.clicked.connect(self.log_car_event)
        self.table.setItemDelegateForColumn(4, StatusDotDelegate(self))
        self.table.setItemDelegateForColumn(5, StatusDotDelegate(self))
        self.table.setItemDelegateForColumn(6, self.enter_delegate)
        self.table.setItemDelegateForColumn(7, self.leave_delegate)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)

        add_button = QPushButton("Add")
        self.bulk_add_button = QPushButton("Bulk add")
        self.bulk_add_button.clicked.connect(self.bulk_add_cars)
        self.edit_button = QPushButton("Edit")
        self.delete_button = QPushButton("Delete")
        self.suffix_button = QPushButton("Set plate suffix")
        self.permit_button = QPushButton("Add permit")
        self.daily_order_button = QPushButton("Add to daily order")
        add_button.clicked.connect(self.add_car)
        self.edit_button.clicked.connect(self.edit_car)
        self.delete_button.clicked.connect(self.delete_car)
        self.suffix_button.clicked.connect(self.set_plate_suffix)
        self.permit_button.clicked.connect(self.add_permit)
        self.daily_order_button.clicked.connect(self.add_to_daily_order)
        self.location_filter.currentIndexChanged.connect(self.refresh)
        self.search_input.textChanged.connect(self.refresh)

        filters = QHBoxLayout()
        filters.addWidget(QLabel("Location:"))
        filters.addWidget(self.location_filter)
        filters.addWidget(self.search_input)
        buttons = QHBoxLayout()
        buttons.addWidget(add_button)
        buttons.addWidget(self.bulk_add_button)
        buttons.addWidget(self.edit_button)
        buttons.addWidget(self.delete_button)
        buttons.addWidget(self.suffix_button)
        buttons.addWidget(self.permit_button)
        buttons.addWidget(self.daily_order_button)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(filters)
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self) -> None:
        current_location = self.location_filter.currentData()
        self.location_filter.blockSignals(True)
        self.location_filter.clear()
        self.location_filter.addItem(ALL_LOCATIONS, None)
        for location in self.service.cars.list_locations():
            self.location_filter.addItem(location, location)
        index = self.location_filter.findData(current_location)
        self.location_filter.setCurrentIndex(max(index, 0))
        self.location_filter.blockSignals(False)
        self.model = CarsModel(self.service.car_rows(self.location_filter.currentData(), self.search_input.text()))
        self.table.setModel(self.model)
        self.table.selectionModel().selectionChanged.connect(self.update_selection_buttons)
        self.update_selection_buttons()

    def show_location(self, location: str | None) -> None:
        # Clear an unrelated plate search so the summary and drill-down agree.
        search_blocked = self.search_input.blockSignals(True)
        location_blocked = self.location_filter.blockSignals(True)
        try:
            self.search_input.clear()
            self.location_filter.setCurrentIndex(max(0, self.location_filter.findData(location)))
        finally:
            self.search_input.blockSignals(search_blocked)
            self.location_filter.blockSignals(location_blocked)
        self.refresh()

    def selected_car_ids(self) -> list[int]:
        return [self.model.row_ids[index.row()]
                for index in self.table.selectionModel().selectedRows()]

    def update_selection_buttons(self, *_args) -> None:
        count = len(self.selected_car_ids())
        self.edit_button.setEnabled(count == 1)
        self.delete_button.setEnabled(count == 1)
        self.suffix_button.setEnabled(count > 0)
        self.permit_button.setEnabled(count == 1)
        self.daily_order_button.setEnabled(count > 0)
        self.daily_order_button.setToolTip(
            f"Add selected cars to the order for {self.service.working_date.isoformat()}"
        )

    def add_permit(self) -> None:
        ids = self.selected_car_ids()
        if len(ids) != 1:
            return
        car = self.service.cars.get_car(ids[0])
        if car is None or car.id is None:
            return
        try:
            dialog = PermitDialog(self, [car], fixed_car_id=car.id)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                permit = dialog.get_permit()
                self.service.permits.add_permit(permit)
                PermitDialog.remember_created_dates(permit)
                self.service.data_changed.emit()
        except Exception as exc:
            self.show_error(exc)

    def add_to_daily_order(self) -> None:
        ids = self.selected_car_ids()
        if not ids:
            return
        day = self.service.working_date
        try:
            added, skipped = self.service.add_cars_to_working_order(ids)
        except Exception as exc:
            self.show_error(exc)
            return
        if len(ids) == 1 and added == 1 and skipped == 0:
            return
        QMessageBox.information(
            self, "Daily order",
            f"Order for {day.isoformat()}: added {added}, already listed {skipped}.",
        )

    def set_plate_suffix(self) -> None:
        ids = self.selected_car_ids()
        if not ids:
            return
        dialog = PlateSuffixDialog(self, self.service.cars.list_plate_suffixes(), len(ids))
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                updated, skipped = self.service.cars.set_plate_suffix(ids, dialog.get_suffix())
                self.service.data_changed.emit()
                if skipped:
                    QMessageBox.information(
                        self, "Set plate suffix",
                        f"Updated {updated}; skipped {skipped} car(s) without license plates.",
                    )
            except Exception as exc:
                self.show_error(exc)

    def bulk_add_cars(self) -> None:
        dialog = BulkCarsDialog(self, self.service.cars)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.service.data_changed.emit()

    def add_car(self) -> None:
        dialog = CarDialog(self, models=self.service.cars.list_models(),
                           locations=self.service.cars.list_locations(),
                           suffixes=self.service.cars.list_plate_suffixes())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.service.cars.add_car(dialog.get_car())
                self.service.data_changed.emit()
            except Exception as exc:
                self.show_error(exc)

    def edit_car(self) -> None:
        ids = self.selected_car_ids()
        if len(ids) != 1:
            return
        car_id = ids[0]
        car = self.service.cars.get_car(car_id)
        if car is None:
            return
        dialog = CarDialog(self, car, models=self.service.cars.list_models(),
                           locations=self.service.cars.list_locations(),
                           suffixes=self.service.cars.list_plate_suffixes())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.service.cars.update_car(dialog.get_car(car_id))
                self.service.data_changed.emit()
            except Exception as exc:
                self.show_error(exc)

    def delete_car(self) -> None:
        ids = self.selected_car_ids()
        if len(ids) != 1:
            return
        car_id = ids[0]
        self.service.cars.delete_car(car_id)
        self.service.data_changed.emit()

    def log_car_event(self, car_id: int, action: str) -> None:
        self.service.log_event(car_id, action)  # type: ignore[arg-type]


class CrudTab(BaseTab):
    def __init__(self, service: ParkingService, kind: str) -> None:
        super().__init__(service)
        self.kind = kind
        self.table = QTableView()
        self.model = SimpleTableModel([], [])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)

        add_button = QPushButton("Add")
        edit_button = QPushButton("Edit")
        delete_button = QPushButton("Delete")
        add_button.clicked.connect(self.add_item)
        edit_button.clicked.connect(self.edit_item)
        delete_button.clicked.connect(self.delete_item)
        buttons = QHBoxLayout()
        buttons.addWidget(add_button)
        buttons.addWidget(edit_button)
        buttons.addWidget(delete_button)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self) -> None:
        cars = {car.id: car for car in self.service.cars.list_cars()}
        if self.kind == "permits":
            permits = self.service.permits.list_permits()
            self.model = SimpleTableModel(
                ["ID", "Car", "Start", "End"],
                [[permit.id, car_label(cars[permit.car_id]), permit.start_date, permit.end_date] for permit in permits],
                [permit.id or 0 for permit in permits],
            )
        else:
            events = self.service.events.list_events()
            self.model = SimpleTableModel(
                ["ID", "Timestamp", "Car", "Type"],
                [[event.id, event.timestamp, car_label(cars[event.car_id]), event.event_type] for event in events],
                [event.id or 0 for event in events],
            )
        self.table.setModel(self.model)

    def add_item(self) -> None:
        cars = self.service.cars.list_cars()
        if not cars:
            QMessageBox.information(self, "No cars", "Add a car before adding related entries.")
            return
        try:
            if self.kind == "permits":
                dialog = PermitDialog(self, cars)
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    permit = dialog.get_permit()
                    self.service.permits.add_permit(permit)
                    PermitDialog.remember_created_dates(permit)
            else:
                dialog = ParkingEventDialog(self, cars)
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    self.service.events.add_event(dialog.get_event())
            self.service.data_changed.emit()
        except Exception as exc:
            self.show_error(exc)

    def edit_item(self) -> None:
        item_id = self.selected_id(self.table, self.model)
        if item_id is None:
            return
        cars = self.service.cars.list_cars()
        try:
            if self.kind == "permits":
                item = next(permit for permit in self.service.permits.list_permits() if permit.id == item_id)
                dialog = PermitDialog(self, cars, item)
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    self.service.permits.update_permit(dialog.get_permit(item_id))
            else:
                item = next(event for event in self.service.events.list_events() if event.id == item_id)
                dialog = ParkingEventDialog(self, cars, item)
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    self.service.events.update_event(dialog.get_event(item_id))
            self.service.data_changed.emit()
        except Exception as exc:
            self.show_error(exc)

    def delete_item(self) -> None:
        item_id = self.selected_id(self.table, self.model)
        if item_id is None:
            return
        if self.kind == "permits":
            self.service.permits.delete_permit(item_id)
        else:
            self.service.events.delete_event(item_id)
        self.service.data_changed.emit()
