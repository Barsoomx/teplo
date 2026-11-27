from datetime import date, datetime

from apps.tariffs.domain.energy import MinuteSample, PhasePlan
from apps.tariffs.domain.meter import MeterReadingDraft, MeterReadingRecord
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.domain.report import ReportSchedule
from apps.tariffs.domain.tariff import TariffBook


class TariffStoreStub:
    def __init__(self, book: TariffBook) -> None:
        self._book = book

    def book(self) -> TariffBook:
        return self._book


class PhasePlanSourceStub:
    def __init__(self, plan: PhasePlan) -> None:
        self._plan = plan

    def plan(self) -> PhasePlan:
        return self._plan


class EnergySampleSourceStub:
    def __init__(self, samples: dict[datetime, MinuteSample]) -> None:
        self._samples = samples
        self._reads: list[tuple[datetime, datetime]] = []

    @property
    def reads(self) -> list[tuple[datetime, datetime]]:
        return self._reads

    def minute_samples(self, start: datetime, end: datetime, plan: PhasePlan) -> dict[datetime, MinuteSample]:  # noqa: ARG002
        self._reads.append((start, end))
        return {minute: sample for minute, sample in self._samples.items() if start <= minute < end}

    def first_minute(self, plan: PhasePlan) -> datetime | None:  # noqa: ARG002
        return min(self._samples, default=None)


class EnergyDayStoreStub:
    def __init__(self, records: dict[date, EnergyDayRecord]) -> None:
        self._records = records
        self._saved: list[EnergyDayRecord] = []

    @property
    def saved(self) -> list[EnergyDayRecord]:
        return self._saved

    def days(self, first: date, last: date) -> dict[date, EnergyDayRecord]:
        return {day: record for day, record in self._records.items() if first <= day <= last}

    def save(self, record: EnergyDayRecord) -> None:
        self._saved.append(record)
        self._records[record.day] = record


class MeterReadingStoreStub:
    def __init__(self, readings: list[MeterReadingRecord]) -> None:
        self._readings = readings
        self._locked = 0

    @property
    def locked(self) -> int:
        return self._locked

    def readings(self) -> list[MeterReadingRecord]:
        return sorted(self._readings, key=lambda reading: reading.taken_at)

    def readings_for_update(self) -> list[MeterReadingRecord]:
        self._locked += 1
        return self.readings()

    def add(self, draft: MeterReadingDraft) -> MeterReadingRecord:
        reading = MeterReadingRecord(
            id=len(self._readings) + 1,
            taken_at=draft.taken_at,
            t1_kwh=draft.t1_kwh,
            t2_kwh=draft.t2_kwh,
            note=draft.note,
        )
        self._readings.append(reading)
        return reading

    def update(self, reading_id: int, draft: MeterReadingDraft) -> MeterReadingRecord:
        reading = MeterReadingRecord(
            id=reading_id,
            taken_at=draft.taken_at,
            t1_kwh=draft.t1_kwh,
            t2_kwh=draft.t2_kwh,
            note=draft.note,
        )
        self._readings = [reading if stored.id == reading_id else stored for stored in self._readings]
        return reading

    def delete(self, reading_id: int) -> None:
        self._readings = [stored for stored in self._readings if stored.id != reading_id]


class EnergyReportStoreStub:
    def __init__(self, schedule: ReportSchedule) -> None:
        self._schedule = schedule
        self._marked: list[date] = []

    @property
    def marked(self) -> list[date]:
        return self._marked

    def schedule(self) -> ReportSchedule:
        return self._schedule

    def mark_reported(self, on: date) -> None:
        self._marked.append(on)
