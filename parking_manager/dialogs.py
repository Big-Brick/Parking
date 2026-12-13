from __future__ import annotations

import re
from datetime import date

from PySide6.QtCore import QDate, QDateTime, QTime
from PySide6.QtWidgets import QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLineEdit, QMessageBox, QPlainTextEdit, QLabel, QSpinBox, QWidget

from parking_manager.widgets import FilterableComboBox
from parking_manager.models import Car, DailyOrderEntry, IndividualPermit, ParkingEvent, car_label


class CarDialog(QDialog):
    def __init__(
        self, parent: QWidget, car: Car | None = None, *,
        models: list[str], locations: list[str], suffixes: list[str] | None = None,
        bulk: bool = False,
    ) -> None:
        super().__init__(parent)
        if bulk and car is not None:
            raise ValueError("Bulk mode is for new cars only")
        self.bulk = bulk
        self.setWindowTitle("Add multiple cars" if bulk else "Car")
        self._car = car
        if bulk:
            self.plate_input = QPlainTextEdit(self)
            self.plate_input.setPlaceholderText("0123, 0456, 0789\nOr one number per line")
            self.plate_input.setTabChangesFocus(True)
            self.plate_input.setMinimumHeight(100)
        else:
            self.plate_input = QLineEdit((car.license_plate or "") if car else "", self)
            self.plate_input.setPlaceholderText("License plate")
        self.one_per_line = QCheckBox("One plate per line (keep spaces inside plates)", self)
        self.bulk_count_label = QLabel(self)
        self.no_plate_count = QSpinBox(self)
        self.no_plate_count.setRange(1, 10000)
        self.no_plate_count.setValue(1)
        self.suffix_input = FilterableComboBox(suffixes or [], car.plate_suffix if car else "", self)
        self.suffix_input.lineEdit().setPlaceholderText("Optional suffix")
        self.no_plate_checkbox = QCheckBox("No license plate (б/н)", self)
        self.no_plate_checkbox.setChecked(car is not None and car.license_plate is None)
        self.no_plate_checkbox.toggled.connect(self.update_plate_fields)
        self.update_plate_fields(self.no_plate_checkbox.isChecked())
        self.model_input = FilterableComboBox(models, car.model if car else "", self)
        self.location_input = FilterableComboBox(locations, car.location if car else "", self)
        form = QFormLayout(self)
        plate_row = QHBoxLayout()
        plate_row.addWidget(self.plate_input, 2)
        plate_row.addWidget(self.suffix_input, 1)
        form.addRow("License plates" if bulk else "License plate", plate_row)
        form.addRow("", self.no_plate_checkbox)
        if bulk:
            form.addRow("", self.one_per_line)
            self.one_per_line.toggled.connect(self.refresh_bulk_count)
            form.addRow("Unnumbered quantity", self.no_plate_count)
            form.addRow("", self.bulk_count_label)
            self.plate_input.textChanged.connect(self.refresh_bulk_count)
            self.no_plate_count.valueChanged.connect(self.refresh_bulk_count)
            self.no_plate_checkbox.toggled.connect(self.refresh_bulk_count)
            self.refresh_bulk_count()
        else:
            self.one_per_line.hide()
            self.bulk_count_label.hide()
            self.no_plate_count.hide()
        form.addRow("Model", self.model_input)
        form.addRow("Location", self.location_input)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self.setTabOrder(self.plate_input, self.suffix_input)
        self.setTabOrder(self.suffix_input, self.no_plate_checkbox)
        if bulk:
            self.setTabOrder(self.no_plate_checkbox, self.one_per_line)
            self.setTabOrder(self.one_per_line, self.no_plate_count)
            self.setTabOrder(self.no_plate_count, self.model_input)
        else:
            self.setTabOrder(self.no_plate_checkbox, self.model_input)
        self.setTabOrder(self.model_input, self.location_input)
        if self.no_plate_checkbox.isChecked():
            self.no_plate_checkbox.setFocus()
        else:
            self.plate_input.setFocus()

    def update_plate_fields(self, no_plate: bool) -> None:
        self.plate_input.setEnabled(not no_plate)
        self.suffix_input.setEnabled(not no_plate)
        self.no_plate_count.setEnabled(self.bulk and no_plate)
        self.one_per_line.setEnabled(self.bulk and not no_plate)

    def plate_numbers(self) -> list[str]:
        if not self.bulk:
            return [self.plate_input.text()]
        text = self.plate_input.toPlainText()
        if self.one_per_line.isChecked():
            return [line.strip() for line in text.splitlines() if line.strip()]
        return [part for part in re.split(r"[\s,;]+", text.strip()) if part]

    def refresh_bulk_count(self, *_args) -> None:
        if self.bulk:
            count = self.no_plate_count.value() if self.no_plate_checkbox.isChecked() else len(self.plate_numbers())
            self.bulk_count_label.setText(f"Cars to add: {count}")

    def get_cars(self) -> list[Car]:
        if not self.bulk:
            return [self.get_car()]
        model = self.model_input.currentText().strip()
        location = self.location_input.currentText().strip()
        if self.no_plate_checkbox.isChecked():
            return [Car(None, None, model, location) for _ in range(self.no_plate_count.value())]
        suffix = self.suffix_input.currentText().strip()
        return [Car(None, number, model, location, suffix) for number in self.plate_numbers()]

    def get_car(self, car_id: int | None = None) -> Car:
        if self.bulk:
            raise ValueError("Use get_cars() in bulk mode")
        plate = self.plate_input.text()
        # Do not normalize an unchanged migrated value.
        if self._car is None or plate != self._car.license_plate:
            plate = plate.strip()
        return Car(
            car_id,
            None if self.no_plate_checkbox.isChecked() else plate,
            self.model_input.currentText().strip(),
            self.location_input.currentText().strip(),
            "" if self.no_plate_checkbox.isChecked() else self.suffix_input.currentText().strip(),
        )

    def accept(self) -> None:
        if not self.no_plate_checkbox.isChecked():
            numbers = self.plate_numbers() if self.bulk else [self.get_car().license_plate]
            if not numbers or any(not plate or not plate.strip() for plate in numbers):
                QMessageBox.warning(self, "Missing license plate", "Enter a number or select No license plate.")
                return
            if self.bulk and len(set(numbers)) != len(numbers):
                QMessageBox.warning(self, "Duplicate license plates", "The same number occurs more than once.")
                return
        if not self.model_input.currentText().strip():
            QMessageBox.warning(self, "Missing model", "Model is required.")
            return
        if not self.location_input.currentText().strip():
            QMessageBox.warning(self, "Missing location", "Location is required.")
            return
        super().accept()


class PlateSuffixDialog(QDialog):
    def __init__(self, parent: QWidget, suffixes: list[str], count: int) -> None:
        super().__init__(parent)
        self.setWindowTitle("Set plate suffix")
        self.suffix_input = FilterableComboBox(suffixes, "", self)
        self.suffix_input.lineEdit().setPlaceholderText("Suffix (empty to clear)")
        form = QFormLayout(self)
        form.addRow(f"Suffix for {count} selected car(s)", self.suffix_input)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.suffix_input.setFocus()

    def get_suffix(self) -> str:
        return self.suffix_input.currentText().strip()

class PermitDialog(QDialog):
    # Session-only defaults, shared by both creation entry points.
    _last_created_dates: tuple[date, date] | None = None

    @classmethod
    def remember_created_dates(cls, permit: IndividualPermit) -> None:
        cls._last_created_dates = (permit.start_date.date(), permit.end_date.date())

    def __init__(
        self, parent: QWidget, cars: list[Car], permit: IndividualPermit | None = None,
        *, fixed_car_id: int | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Permit")
        self.car_combo = QComboBox()
        for car in cars:
            self.car_combo.addItem(car_label(car), car.id)
        start = QDateTime.currentDateTime()
        if fixed_car_id is not None and permit is None:
            start.setTime(QTime(0, 0))
        end = start.addDays(1)
        if permit is None and self._last_created_dates is not None:
            start_day, end_day = self._last_created_dates
            start.setDate(QDate(start_day.year, start_day.month, start_day.day))
            end.setDate(QDate(end_day.year, end_day.month, end_day.day))
        self.start_input = QDateTimeEdit(start)
        self.start_input.setCalendarPopup(True)
        self.end_input = QDateTimeEdit(end)
        self.end_input.setCalendarPopup(True)
        if permit:
            self.car_combo.setCurrentIndex(max(self.car_combo.findData(permit.car_id), 0))
            self.start_input.setDateTime(QDateTime(permit.start_date))
            self.end_input.setDateTime(QDateTime(permit.end_date))
        if fixed_car_id is not None:
            index = self.car_combo.findData(fixed_car_id)
            if index < 0:
                raise ValueError("Selected car is unavailable")
            self.car_combo.setCurrentIndex(index)
            self.car_combo.setEnabled(False)
        form = QFormLayout(self)
        form.addRow("Car", self.car_combo)
        form.addRow("Start", self.start_input)
        form.addRow("End", self.end_input)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def get_permit(self, permit_id: int | None = None) -> IndividualPermit:
        return IndividualPermit(
            permit_id,
            int(self.car_combo.currentData()),
            self.start_input.dateTime().toPython(),
            self.end_input.dateTime().toPython(),
        )

    def accept(self) -> None:
        if self.end_input.dateTime() < self.start_input.dateTime():
            QMessageBox.warning(self, "Invalid date range", "End date must be after start date.")
            return
        super().accept()


class DailyOrderEntryDialog(QDialog):
    def __init__(
        self, parent: QWidget, cars: list[Car], permits: list[IndividualPermit],
        order_date: date, entries: list[DailyOrderEntry],
        entry: DailyOrderEntry | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Daily order entry")
        self._permits = permits
        self._order_date = order_date
        self._entry = entry
        listed = {e.car_id for e in entries if entry is None or e.car_id != entry.car_id}
        self.car_combo = QComboBox()
        self.car_combo.setPlaceholderText("Select a car")
        for car in cars:
            if car.id not in listed:
                self.car_combo.addItem(car_label(car), car.id)
        self.car_combo.setCurrentIndex(self.car_combo.findData(entry.car_id) if entry else -1)
        self.permit_combo = QComboBox()
        self.car_combo.currentIndexChanged.connect(self._update_permits)
        self._update_permits()
        if entry:
            self.permit_combo.setCurrentIndex(max(0, self.permit_combo.findData(entry.permit_id)))
        form = QFormLayout(self)
        form.addRow("Order date", order_date.isoformat())
        form.addRow("Car", self.car_combo)
        form.addRow("Permit", self.permit_combo)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _update_permits(self) -> None:
        car_id = self.car_combo.currentData()
        self.permit_combo.clear()
        self.permit_combo.setEnabled(car_id is not None)
        self.permit_combo.addItem("No permit", None)
        permits = [p for p in self._permits if p.car_id == car_id]
        for permit in permits:
            start = permit.start_date.strftime("%Y-%m-%d %H:%M")
            end = permit.end_date.strftime("%Y-%m-%d %H:%M")
            self.permit_combo.addItem(f"#{permit.id} — {start} – {end}", permit.id)
        valid = [p for p in permits if p.start_date.date() <= self._order_date <= p.end_date.date()]
        if len(valid) == 1:
            self.permit_combo.setCurrentIndex(self.permit_combo.findData(valid[0].id))

    def get_entry(self) -> DailyOrderEntry:
        return DailyOrderEntry(int(self.car_combo.currentData()), self.permit_combo.currentData())

    def accept(self) -> None:
        if self.car_combo.currentData() is None:
            QMessageBox.warning(self, "Missing car", "Select an available car.")
            return
        super().accept()


class ParkingEventDialog(QDialog):
    def __init__(self, parent: QWidget, cars: list[Car], event: ParkingEvent | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Parking event")
        self.car_combo = QComboBox()
        for car in cars:
            self.car_combo.addItem(car_label(car), car.id)
        self.type_combo = QComboBox()
        self.type_combo.addItems(["entering", "leaving"])
        self.timestamp_input = QDateTimeEdit(QDateTime.currentDateTime())
        self.timestamp_input.setCalendarPopup(True)
        if event:
            self.car_combo.setCurrentIndex(max(self.car_combo.findData(event.car_id), 0))
            self.type_combo.setCurrentText(event.event_type)
            self.timestamp_input.setDateTime(QDateTime(event.timestamp))
        form = QFormLayout(self)
        form.addRow("Car", self.car_combo)
        form.addRow("Type", self.type_combo)
        form.addRow("Timestamp", self.timestamp_input)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def get_event(self, event_id: int | None = None) -> ParkingEvent:
        return ParkingEvent(
            event_id,
            int(self.car_combo.currentData()),
            self.type_combo.currentText(),  # type: ignore[arg-type]
            self.timestamp_input.dateTime().toPython(),
        )
