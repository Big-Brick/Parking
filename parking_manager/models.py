from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

ISO_DATETIME = "%Y-%m-%dT%H:%M:%S"
ISO_DATE = "%Y-%m-%d"
ALL_LOCATIONS = "All locations"
EventType = Literal["entering", "leaving"]


@dataclass(slots=True)
class Car:
    id: int | None
    license_plate: str | None
    model: str
    location: str
    plate_suffix: str = ""

    @property
    def full_license_plate(self) -> str:
        if self.license_plate is None:
            return "б/н"
        return f"{self.license_plate} {self.plate_suffix}" if self.plate_suffix else self.license_plate


@dataclass(slots=True)
class IndividualPermit:
    id: int | None
    car_id: int
    start_date: datetime
    end_date: datetime


@dataclass(slots=True)
class DailyOrderEntry:
    car_id: int
    permit_id: int | None = None


@dataclass(slots=True)
class DailyOrder:
    id: int | None
    order_date: date
    entries: list[DailyOrderEntry] = field(default_factory=list)


@dataclass(slots=True)
class ParkingEvent:
    id: int | None
    car_id: int
    event_type: EventType
    timestamp: datetime


@dataclass(slots=True)
class CarDisplayRow:
    car_id: int
    license_plate: str
    model: str
    location: str
    has_valid_individual_permit: bool
    is_on_daily_list: bool


@dataclass(slots=True)
class LocationSummary:
    location: str
    total: int = 0
    daily_order: int = 0
    valid_permit: int = 0


def to_iso_datetime(value: datetime) -> str:
    return value.replace(microsecond=0).strftime(ISO_DATETIME)


def car_label(car: Car) -> str:
    return f"{car.full_license_plate} — {car.model} ({car.location})"
