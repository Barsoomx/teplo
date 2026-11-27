from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from decimal import Decimal

from apps.climate.domain.modes import ZoneKind

MIDNIGHT = time(0)
DAY_MINUTES = 24 * 60
BOOST_DURATION = timedelta(hours=2)
MANUAL_HOLD = timedelta(hours=2)


@dataclass(frozen=True, kw_only=True)
class FloorSetpoints:
    comfort: Decimal
    night: Decimal
    boost: Decimal
    idle: Decimal
    limit: Decimal


@dataclass(frozen=True, kw_only=True)
class AirTargets:
    comfort: Decimal
    night: Decimal


@dataclass(frozen=True, kw_only=True)
class ComfortWindow:
    weekday: int
    start: time
    end: time

    @property
    def ends_at_midnight(self) -> bool:
        return self.end == MIDNIGHT

    @property
    def start_minute(self) -> int:
        return self.start.hour * 60 + self.start.minute

    @property
    def end_minute(self) -> int:
        return DAY_MINUTES if self.ends_at_midnight else self.end.hour * 60 + self.end.minute

    def starts_on(self, day: date, zone: tzinfo | None) -> datetime:
        return datetime.combine(day, self.start, tzinfo=zone)

    def ends_on(self, day: date, zone: tzinfo | None) -> datetime:
        end_day = day + timedelta(days=1) if self.ends_at_midnight else day
        return datetime.combine(end_day, self.end, tzinfo=zone)


@dataclass(frozen=True, kw_only=True)
class ZoneSettings:
    slug: str
    name: str
    kind: ZoneKind
    thermostat_slug: str
    air_sensor_slug: str | None
    heating_enabled: bool
    live_control: bool
    air_control_live: bool
    setpoints: FloorSetpoints
    air_targets: AirTargets
    preheat_lead: timedelta
    windows: tuple[ComfortWindow, ...]
    boost_until: datetime | None
    last_command_at: datetime | None
    last_dry_run_at: datetime | None
    last_air_dry_run_at: datetime | None
    room_slug: str | None = None
    manual_until: datetime | None = None
    peak_exempt: bool = False

    def is_boosted(self, now: datetime) -> bool:
        return self.boost_until is not None and now < self.boost_until <= now + BOOST_DURATION

    def held_by_hand(self, now: datetime) -> bool:
        return self.manual_until is not None and now < self.manual_until <= now + MANUAL_HOLD
