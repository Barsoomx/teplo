from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.core.domain.usecases.base import BaseUseCase
from apps.tariffs.domain.energy import EnergyAmount
from apps.tariffs.domain.meter import Calibration, EnergyForecast, MeterReadingRecord
from apps.tariffs.domain.ports import MeterReadingStore
from apps.tariffs.domain.tariff import Register, TariffSchedule
from apps.tariffs.repositories.meter_reading import MeterReadingRepository
from apps.tariffs.services.energy_figures import (
    DAYS_LOGGED,
    NO_CORRECTION,
    EnergySince,
    calibration_between,
    energy_since,
    first_day,
    month_forecast,
)
from apps.tariffs.services.energy_ledger import EnergyLedger, EnergyLedgers

READINGS_LISTED = 6


@dataclass(frozen=True, kw_only=True)
class GetEnergySummaryInputDTO:
    now: datetime


@dataclass(frozen=True, kw_only=True)
class EnergyDayRow:
    day: date
    amount: EnergyAmount
    shown: EnergyAmount | None
    coverage: Decimal | None
    partial_share: Decimal | None
    closed: bool
    pending: bool


@dataclass(frozen=True, kw_only=True)
class GetEnergySummaryOutputDTO:
    now: datetime
    schedule: TariffSchedule | None
    register: Register | None
    peak_until: datetime | None
    voltage: Decimal
    readings: tuple[MeterReadingRecord, ...]
    since: EnergySince | None
    calibration: Calibration | None
    calibration_pending: bool
    forecast: EnergyForecast | None
    days: tuple[EnergyDayRow, ...]
    pending_days: tuple[date, ...]


class GetEnergySummaryUseCase(BaseUseCase[GetEnergySummaryInputDTO, GetEnergySummaryOutputDTO]):
    def __init__(self, readings: MeterReadingStore, ledgers: EnergyLedgers) -> None:
        super().__init__()
        self._readings = readings
        self._ledgers = ledgers

    @classmethod
    def init(cls) -> 'GetEnergySummaryUseCase':
        return cls(readings=MeterReadingRepository(), ledgers=EnergyLedgers.init())

    def _execute(self, input_dto: GetEnergySummaryInputDTO) -> GetEnergySummaryOutputDTO:
        now = timezone.localtime(input_dto.now)
        readings = self._readings.readings()
        last = readings[-1] if readings else None
        previous = readings[-2] if len(readings) > 1 else None
        ledger = self._ledgers.open(first_day(now, previous, last), now.date())
        book = ledger.basis.book
        calibration, calibration_pending = calibration_between(ledger, previous, last)
        factor = NO_CORRECTION if calibration is None else calibration.factor
        since = None if last is None else energy_since(ledger, last, now, factor)
        return GetEnergySummaryOutputDTO(
            now=now,
            schedule=book.schedule_at(now),
            register=book.register_at(now),
            peak_until=book.peak_until(now),
            voltage=ledger.basis.plan.voltage,
            readings=tuple(reversed(readings[-READINGS_LISTED:])),
            since=since,
            calibration=calibration,
            calibration_pending=calibration_pending,
            forecast=None if last is None or since is None else month_forecast(ledger, last, since, now, factor),
            days=_days(ledger, now.date(), None if calibration is None else calibration.factor),
            pending_days=tuple(sorted(ledger.pending)),
        )


def _days(ledger: EnergyLedger, today: date, factor: Decimal | None) -> tuple[EnergyDayRow, ...]:
    rows: list[EnergyDayRow] = []
    for offset in range(DAYS_LOGGED):
        day = today - timedelta(days=offset)
        record = ledger.stored(day)
        if record is not None:
            rows.append(
                EnergyDayRow(
                    day=day,
                    amount=record.tally.amount,
                    shown=None if factor is None else record.tally.amount.scaled(factor).rounded(),
                    coverage=record.tally.coverage,
                    partial_share=record.tally.partial_share,
                    closed=record.closed,
                    pending=day < today and not ledger.settled(record),
                ),
            )
    return tuple(rows)
