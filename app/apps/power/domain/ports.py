from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol

from apps.devices.domain.kinds import DeviceKind
from apps.power.domain.control import LoadControl
from apps.power.domain.ev_detection import OpenEvCharge
from apps.power.domain.load_config import LoadConfig, LoadConfigRecord, LoadSettingsConfig, LoadSettingsRecord
from apps.power.domain.loads import LearnedPhase, LiveShed, LoadRecord
from apps.power.domain.outage import OutageRecord, PowerCut


class OutageStore(Protocol):
    def add(self, power_cut: PowerCut) -> OutageRecord | None: ...


class OutageJournal(Protocol):
    def add(self, kind: str, subject: str, payload: dict[str, object], created_at: datetime) -> None: ...


class LoadStore(Protocol):
    def all_records(self) -> list[LoadRecord]: ...

    def live_zone_slugs(self) -> frozenset[str]: ...

    def live_source_slugs(self) -> frozenset[str]: ...

    def mark_shed(self, slug: str, shed: LiveShed) -> None: ...

    def clear_shed(self, slug: str) -> None: ...

    def save_learned(self, slug: str, learned: LearnedPhase) -> None: ...


class LoadSettingsStore(Protocol):
    def control(self) -> LoadControl: ...


class DeviceDirectory(Protocol):
    def slugs_of_kind(self, kind: DeviceKind) -> list[str]: ...


class ZoneSwitch(Protocol):
    def switch_off(self, zone: str, thermostat: str, at: datetime) -> bool: ...

    def switch_on(
        self,
        zone: str,
        thermostat: str,
        at: datetime,
        *,
        stamped_at: datetime | None,
        read_at: float,
    ) -> bool: ...


class ZoneWriteStamps(Protocol):
    def mark_commanded(self, slug: str, at: datetime) -> None: ...

    def mark_shed(self, slug: str, at: datetime) -> None: ...


class SourceSwitch(Protocol):
    def switch_off(self, source: str, unit: str, at: datetime) -> bool: ...

    def switch_on(
        self,
        source: str,
        unit: str,
        at: datetime,
        *,
        stamped_at: datetime | None,
        read_at: float,
        interval: timedelta,
    ) -> bool: ...


class SourceWriteStamps(Protocol):
    def mark_commanded(self, slug: str, at: datetime, *, power: bool, setpoint: Decimal | None) -> None: ...

    def mark_shed(self, slug: str, at: datetime) -> None: ...


class LoadSettingsConfigStore(Protocol):
    def config_record(self) -> LoadSettingsRecord: ...

    def config_record_for_update(self) -> LoadSettingsRecord: ...

    def save_config(self, config: LoadSettingsConfig, fields: Collection[str]) -> None: ...


class LoadConfigStore(Protocol):
    def config_records(self) -> list[LoadConfigRecord]: ...

    def config_records_for_update(self) -> list[LoadConfigRecord]: ...

    def save_configs(self, configs: Mapping[str, LoadConfig]) -> None: ...


class EvChargeJournal(Protocol):
    def open_charges(self) -> tuple[OpenEvCharge, ...]: ...
