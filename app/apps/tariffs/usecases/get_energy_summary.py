from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.core.domain.usecases.base import BaseUseCase
from apps.tariffs.domain.energy import EnergyAmount, EnergyTally
from apps.tariffs.domain.meter import (
    RECENT_PERIOD,
    Calibration,
    EnergyForecast,
    ForecastBasis,
    MeterReadingRecord,
    MeterValues,
    calibrate,
    forecast,
    forecast_basis,
    meter_now,
)
from apps.tariffs.domain.ports import MeterReadingStore
from apps.tariffs.domain.tariff import Register, TariffSchedule
from apps.tariffs.repositories.meter_reading import MeterReadingRepository
from apps.tariffs.services.energy_ledger import EnergyLedger, EnergyLedgers

DAYS_LOGGED = 31
READINGS_LISTED = 6
NO_CORRECTION = Decimal(1)


@dataclass(frozen=True, kw_only=True)
class GetEnergySummaryInputDTO:
    now: datetime


@dataclass(frozen=True, kw_only=True)
class EnergySince:
    reading: MeterReadingRecord
    seen: EnergyTally
    shown: EnergyAmount
    meter: MeterValues


@dataclass(frozen=True, kw_only=True)
class EnergyDayRow:
    day: date
    amount: EnergyAmount
    coverage: Decimal | None
    closed: bool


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
    forecast: EnergyForecast | None
    days: tuple[EnergyDayRow, ...]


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
        ledger = self._ledgers.open(_first_day(now, previous, last), now.date())
        book = ledger.basis.book
        calibration = None if previous is None or last is None else self._calibration(ledger, previous, last)
        factor = NO_CORRECTION if calibration is None else calibration.factor
        since = None if last is None else _since(ledger, last, now, factor)
        return GetEnergySummaryOutputDTO(
            now=now,
            schedule=book.schedule_at(now),
            register=book.register_at(now),
            peak_until=book.peak_until(now),
            voltage=ledger.basis.plan.voltage,
            readings=tuple(reversed(readings[-READINGS_LISTED:])),
            since=since,
            calibration=calibration,
            forecast=None if last is None or since is None else _forecast(ledger, last, since, now, factor),
            days=_days(ledger, now.date()),
        )

    @staticmethod
    def _calibration(
        ledger: EnergyLedger,
        previous: MeterReadingRecord,
        last: MeterReadingRecord,
    ) -> Calibration | None:
        return calibrate(previous, last, ledger.between(previous.taken_at, last.taken_at).amount)


def _first_day(now: datetime, previous: MeterReadingRecord | None, last: MeterReadingRecord | None) -> date:
    moments = [now - RECENT_PERIOD, now - timedelta(days=DAYS_LOGGED)]
    moments.extend(reading.taken_at for reading in (previous, last) if reading is not None)
    return timezone.localtime(min(moments)).date()


def _since(ledger: EnergyLedger, last: MeterReadingRecord, now: datetime, factor: Decimal) -> EnergySince:
    seen = ledger.between(last.taken_at, now)
    shown = seen.amount.scaled(factor).rounded()
    return EnergySince(reading=last, seen=seen, shown=shown, meter=meter_now(last, shown))


def _forecast(
    ledger: EnergyLedger,
    last: MeterReadingRecord,
    since: EnergySince,
    now: datetime,
    factor: Decimal,
) -> EnergyForecast | None:
    elapsed = now - last.taken_at
    basis = forecast_basis(elapsed)
    if basis is ForecastBasis.SINCE_READING:
        rate_amount, rate_span = since.seen.amount, elapsed
    else:
        rate_amount, rate_span = ledger.between(now - RECENT_PERIOD, now).amount, RECENT_PERIOD
    estimate = forecast(
        last,
        now,
        since=since.seen.amount.scaled(factor),
        rate_amount=rate_amount.scaled(factor),
        rate_span=rate_span,
        basis=basis,
    )
    if estimate is None:
        return None

    return EnergyForecast(amount=estimate.amount.rounded(), period_end=estimate.period_end, basis=estimate.basis)


def _days(ledger: EnergyLedger, today: date) -> tuple[EnergyDayRow, ...]:
    rows: list[EnergyDayRow] = []
    for offset in range(DAYS_LOGGED):
        day = today - timedelta(days=offset)
        record = ledger.stored(day)
        if record is not None:
            rows.append(
                EnergyDayRow(
                    day=day,
                    amount=record.tally.amount,
                    coverage=record.tally.coverage,
                    closed=record.closed,
                ),
            )
    return tuple(rows)
