from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import QObject, Signal

from parking_manager.database import DatabaseManager
from parking_manager.models import CarDisplayRow, EventType, LocationSummary
from parking_manager.repositories import CarRepository, DailyOrderRepository, ParkingEventRepository, PermitRepository


class ParkingService(QObject):
    data_changed = Signal()
    working_date_changed = Signal(object)

    def __init__(self, db: DatabaseManager) -> None:
        super().__init__()
        self.cars = CarRepository(db)
        self.permits = PermitRepository(db)
        self.daily = DailyOrderRepository(db)
        self.events = ParkingEventRepository(db)
        self._working_date = date.today()
        self.daily.ensure_order(self._working_date)

    @property
    def working_date(self) -> date:
        return self._working_date

    def set_working_date(self, day: date) -> None:
        # The UI selects a date, not a potentially stale order ID.
        self.daily.ensure_order(day)
        self._working_date = day
        self.working_date_changed.emit(day)
        self.data_changed.emit()

    def car_rows(self, location_filter: str | None, plate_query: str) -> list[CarDisplayRow]:
        now = datetime.now()
        today = self.working_date
        normalized_query = plate_query.strip().lower()
        rows: list[CarDisplayRow] = []
        for car in self.cars.list_cars():
            if location_filter and car.location != location_filter:
                continue
            if normalized_query and normalized_query not in car.full_license_plate.lower():
                continue
            if car.id is None:
                continue
            rows.append(
                CarDisplayRow(
                    car.id,
                    car.full_license_plate,
                    car.model,
                    car.location,
                    self.permits.has_valid_permit(car.id, now),
                    self.daily.is_car_on_daily_list(car.id, today),
                )
            )
        return rows

    def location_summaries(self) -> list[LocationSummary]:
        # Use the same date and permit-validity semantics as the Cars tab.
        # Start with the persistent vocabulary to include empty locations.
        summaries = {name: LocationSummary(name) for name in self.cars.list_locations()}
        for car in self.car_rows(None, ""):
            summary = summaries.setdefault(car.location, LocationSummary(car.location))
            summary.total += 1
            summary.daily_order += int(car.is_on_daily_list)
            summary.valid_permit += int(car.has_valid_individual_permit)
        return sorted(summaries.values(), key=lambda row: (row.location.casefold(), row.location))

    def add_cars_to_working_order(self, car_ids: list[int]) -> tuple[int, int]:
        result = self.daily.add_cars_for_date(self.working_date, car_ids)
        if car_ids:
            self.data_changed.emit()
        return result

    def log_event(self, car_id: int, event_type: EventType) -> None:
        self.events.log(car_id, event_type)
        self.data_changed.emit()
