from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol

from apps.climate.domain.climate_config import ClimateConfig, ClimateConfigRecord
from apps.climate.domain.comfort_windows import RoomWeek
from apps.climate.domain.control import ClimateGates
from apps.climate.domain.drive import StartAnswer, ZoneStart
from apps.climate.domain.fast_source import SourceStart
from apps.climate.domain.heat_sources import FireplaceRecord, SourceSettings
from apps.climate.domain.learning import HeatUpModel, ZoneLearningEntry, ZoneLearningRecord
from apps.climate.domain.room_climate import (
    RoomClimateConfig,
    RoomClimateConfigRecord,
    RoomClimateSettings,
    RoomOverride,
)
from apps.climate.domain.room_intent import GuestsRecord
from apps.climate.domain.sensors import ClimateSensors
from apps.climate.domain.write_guard import WriteReservation
from apps.climate.domain.zone import ComfortWindow, ZoneSettings
from apps.climate.domain.zone_config import ZoneConfig, ZoneConfigRecord
from apps.presence.domain.occupancy import Occupancy
from apps.tariffs.domain.tariff import PeakSpan


class ZoneStore(Protocol):
    def all_settings(self) -> list[ZoneSettings]: ...

    def mark_commanded(self, slug: str, at: datetime) -> None: ...

    def mark_dry_run(self, slug: str, at: datetime) -> None: ...

    def mark_air_dry_run(self, slug: str, at: datetime) -> None: ...


class ZoneBoostStore(Protocol):
    def boost(self, slug: str, until: datetime, *, clear_stamps: bool) -> None: ...


class ZoneHoldStore(Protocol):
    def hold_by_hand(self, slug: str, until: datetime, *, stamped_at: datetime | None) -> bool: ...


class ClimateGatesStore(Protocol):
    def gates(self) -> ClimateGates: ...


class PeakStore(Protocol):
    def peak_at(self, now: datetime) -> PeakSpan | None: ...


class ClimateSensorsStore(Protocol):
    def sensors(self) -> ClimateSensors: ...


class ZoneLearningStore(Protocol):
    def all_records(self) -> dict[str, ZoneLearningRecord]: ...

    def save_heat_up(self, slug: str, heat_up: HeatUpModel, *, resets: int) -> bool: ...

    def save_early_stop_offset(self, slug: str, offset: Decimal, *, resets: int) -> bool: ...


class ZoneLearningResetStore(Protocol):
    def record_for_update(self, slug: str) -> ZoneLearningEntry | None: ...

    def reset(self, slug: str) -> None: ...


class FireplaceStore(Protocol):
    def fireplaces(self) -> list[FireplaceRecord]: ...


class FireplaceMarkStore(Protocol):
    def fireplaces_for_update(self, room: str | None) -> list[FireplaceRecord]: ...

    def save_lit_until(self, slug: str, until: datetime | None) -> None: ...


class HeatSourceStore(Protocol):
    def commanded_settings(self) -> list[SourceSettings]: ...

    def mark_commanded(self, slug: str, at: datetime, *, power: bool, setpoint: Decimal | None) -> None: ...

    def mark_dry_run(self, slug: str, at: datetime) -> None: ...


class SourceHoldStore(Protocol):
    def hold_by_hand(self, slug: str, until: datetime, *, stamped_at: datetime | None) -> bool: ...


class SourceLoadGate(Protocol):
    def held_sources(self) -> frozenset[str]: ...

    def gated_sources(self) -> frozenset[str]: ...

    def ask_source_starts(self, starts: Sequence[SourceStart], now: datetime) -> dict[str, StartAnswer]: ...

    def note_source_started(self, source: str) -> None: ...


class LoadGate(Protocol):
    def held_zones(self) -> frozenset[str]: ...

    def gated_zones(self) -> frozenset[str]: ...

    def ask_starts(self, starts: Sequence[ZoneStart], now: datetime) -> dict[str, StartAnswer]: ...

    def note_started(self, zone: str) -> None: ...


class WriteGate(Protocol):
    def allows(self, key: str, at: datetime, *, stamped_at: datetime | None, read_at: float) -> bool: ...

    def reserve(
        self,
        key: str,
        at: datetime,
        *,
        stamped_at: datetime | None,
        read_at: float,
    ) -> WriteReservation | None: ...

    def override(self, key: str, at: datetime) -> WriteReservation: ...

    def written_between(self, key: str, since: float, until: float) -> bool: ...

    def stamping(self, reservation: WriteReservation) -> AbstractContextManager[None]: ...

    def stored(self, reservation: WriteReservation) -> None: ...

    def write(self, reservation: WriteReservation, command: Callable[[], None]) -> bool: ...

    def send(self, reservation: WriteReservation, command: Callable[[], None]) -> None: ...

    def resume(self, key: str, at: datetime, *, elapsed: timedelta) -> None: ...

    def clearing(self, keys: Collection[str]) -> AbstractContextManager[frozenset[str]]: ...


class SourceWrites(Protocol):
    def allows(
        self,
        key: str,
        at: datetime,
        *,
        stamped_at: datetime | None,
        read_at: float,
        interval: timedelta,
    ) -> bool: ...

    def reserve(
        self,
        key: str,
        at: datetime,
        *,
        stamped_at: datetime | None,
        read_at: float,
        interval: timedelta,
    ) -> WriteReservation | None: ...

    def override(self, key: str, at: datetime) -> WriteReservation: ...

    def written_between(self, key: str, since: float, until: float) -> bool: ...

    def stamping(self, reservation: WriteReservation) -> AbstractContextManager[None]: ...

    def stored(self, reservation: WriteReservation) -> None: ...

    def write(self, reservation: WriteReservation, command: Callable[[], None]) -> bool: ...

    def send(self, reservation: WriteReservation, command: Callable[[], None]) -> None: ...

    def resume(self, key: str, at: datetime, *, elapsed: timedelta) -> None: ...


class ZoneConfigStore(Protocol):
    def config_records(self) -> list[ZoneConfigRecord]: ...

    def config_for_update(self, slug: str) -> ZoneConfig: ...

    def save_config(self, slug: str, config: ZoneConfig, fields: Collection[str]) -> None: ...


class ClimateConfigStore(Protocol):
    def config_record(self) -> ClimateConfigRecord: ...

    def config_record_for_update(self) -> ClimateConfigRecord: ...

    def save_config(self, config: ClimateConfig, fields: Collection[str]) -> None: ...


class RoomClimateStore(Protocol):
    def all_settings(self) -> list[RoomClimateSettings]: ...


class RoomOverrideStore(Protocol):
    def comfort_for_update(self, slug: str) -> RoomClimateSettings: ...

    def save_override(self, slug: str, override: RoomOverride | None) -> None: ...


class GuestsStore(Protocol):
    def guests(self) -> GuestsRecord: ...

    def guests_for_update(self) -> GuestsRecord: ...

    def save_guests(self, until: datetime | None) -> None: ...


class RoomClimateConfigStore(Protocol):
    def config_records(self) -> list[RoomClimateConfigRecord]: ...

    def config_for_update(self, slug: str) -> RoomClimateConfigRecord: ...

    def save_config(self, slug: str, config: RoomClimateConfig, fields: Collection[str]) -> None: ...


class OccupancyStore(Protocol):
    def snapshot(self) -> Mapping[str, Occupancy]: ...


class ComfortWindowStore(Protocol):
    def weeks(self) -> list[RoomWeek]: ...

    def week_for_update(self, slug: str) -> RoomWeek: ...

    def window_week_for_update(self, window_id: int) -> RoomWeek: ...

    def replace_days(self, slug: str, days: Mapping[int, Sequence[ComfortWindow]]) -> None: ...
