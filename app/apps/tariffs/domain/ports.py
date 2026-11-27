from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from apps.tariffs.domain.energy import EnergyTally, MinuteSample, PhasePlan
from apps.tariffs.domain.meter import MeterReadingDraft, MeterReadingRecord
from apps.tariffs.domain.report import ReportSchedule
from apps.tariffs.domain.tariff import TariffBook


@dataclass(frozen=True, kw_only=True)
class EnergyDayRecord:
    day: date
    tally: EnergyTally
    basis: str
    closed: bool
    computed_at: datetime


class TariffStore(Protocol):
    def book(self) -> TariffBook: ...


class MeterReadingStore(Protocol):
    def readings(self) -> list[MeterReadingRecord]: ...

    def readings_for_update(self) -> list[MeterReadingRecord]: ...

    def add(self, draft: MeterReadingDraft) -> MeterReadingRecord: ...

    def update(self, reading_id: int, draft: MeterReadingDraft) -> MeterReadingRecord: ...

    def delete(self, reading_id: int) -> None: ...


class EnergyDayStore(Protocol):
    def days(self, first: date, last: date) -> dict[date, EnergyDayRecord]: ...

    def save(self, record: EnergyDayRecord) -> None: ...


class EnergySampleSource(Protocol):
    def minute_samples(self, start: datetime, end: datetime, plan: PhasePlan) -> dict[datetime, MinuteSample]: ...

    def first_minute(self, plan: PhasePlan) -> datetime | None: ...


class PhasePlanSource(Protocol):
    def plan(self) -> PhasePlan: ...


class JournalWriter(Protocol):
    def add(self, kind: str, subject: str, payload: dict[str, object], created_at: datetime) -> None: ...


class EnergyReportStore(Protocol):
    def schedule(self) -> ReportSchedule: ...

    def mark_reported(self, on: date) -> None: ...
