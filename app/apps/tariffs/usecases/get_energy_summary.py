from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.core.domain.usecases.base import BaseUseCase
from apps.tariffs.domain.energy import NO_HOURS, EnergyAmount, EnergyTally, mean_hours
from apps.tariffs.domain.meter import (
    RECENT_PERIOD,
    Calibration,
    EnergyForecast,
    ForecastBasis,
    MeterReadingRecord,
    MeterValues,
    calibrate,
    flat_profile,
    forecast,
    meter_now,
    period_end,
)
from apps.tariffs.domain.ports import MeterReadingStore
from apps.tariffs.domain.tariff import Register, TariffSchedule
from apps.tariffs.repositories.meter_reading import MeterReadingRepository
from apps.tariffs.services.energy_ledger import EnergyLedger, EnergyLedgers

DAYS_LOGGED = 31
PROFILE_DAYS = 7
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
        ledger = self._ledgers.open(_first_day(now, previous, last), now.date())
        book = ledger.basis.book
        calibration, calibration_pending = _calibration(ledger, previous, last)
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
            calibration_pending=calibration_pending,
            forecast=None if last is None or since is None else _forecast(ledger, last, since, now, factor),
            days=_days(ledger, now.date(), None if calibration is None else calibration.factor),
            pending_days=tuple(sorted(ledger.pending)),
        )


def _first_day(now: datetime, previous: MeterReadingRecord | None, last: MeterReadingRecord | None) -> date:
    moments = [now - RECENT_PERIOD, now - timedelta(days=DAYS_LOGGED)]
    moments.extend(reading.taken_at for reading in (previous, last) if reading is not None)
    return timezone.localtime(min(moments)).date()


def _calibration(
    ledger: EnergyLedger,
    previous: MeterReadingRecord | None,
    last: MeterReadingRecord | None,
) -> tuple[Calibration | None, bool]:
    if previous is None or last is None:
        return None, False

    pending = ledger.pending
    seen = ledger.between(previous.taken_at, last.taken_at)
    if ledger.pending - pending:
        return None, True

    return calibrate(previous, last, seen), False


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
    end = period_end(last)
    if now >= end:
        ended = ledger.between(last.taken_at, end).amount.scaled(factor).rounded()
        return EnergyForecast(amount=ended, period_end=end, basis=ForecastBasis.PERIOD_ENDED)

    days = _profile_days(ledger, now.date())
    if days:
        profile, basis = mean_hours(days), ForecastBasis.LAST_7_DAYS
    else:
        flat = flat_profile(since.seen.amount, now - last.taken_at)
        if flat is None:
            return None

        profile, basis = flat, ForecastBasis.SINCE_READING
    estimate = forecast(
        last,
        now,
        so_far=since.seen.amount.scaled(factor),
        profile=tuple(hour * factor for hour in profile),
        basis=basis,
        book=ledger.basis.book,
    )
    return EnergyForecast(amount=estimate.amount.rounded(), period_end=estimate.period_end, basis=estimate.basis)


def _profile_days(ledger: EnergyLedger, today: date) -> list[tuple[Decimal, ...]]:
    days: list[tuple[Decimal, ...]] = []
    for offset in range(1, PROFILE_DAYS + 1):
        record = ledger.stored(today - timedelta(days=offset))
        if record is not None and ledger.settled(record) and record.tally.hourly != NO_HOURS:
            days.append(record.tally.hourly)
    return days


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
