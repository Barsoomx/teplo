from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.tariffs.domain.energy import NO_HOURS, EnergyAmount, EnergyTally, mean_hours
from apps.tariffs.domain.meter import (
    FULL_COVERAGE,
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
from apps.tariffs.services.energy_ledger import EnergyLedger

DAYS_LOGGED = 31
PROFILE_DAYS = 7
NO_CORRECTION = Decimal(1)


@dataclass(frozen=True, kw_only=True)
class EnergySince:
    reading: MeterReadingRecord
    seen: EnergyTally
    shown: EnergyAmount
    meter: MeterValues


def first_day(now: datetime, previous: MeterReadingRecord | None, last: MeterReadingRecord | None) -> date:
    moments = [now - RECENT_PERIOD, now - timedelta(days=DAYS_LOGGED)]
    moments.extend(reading.taken_at for reading in (previous, last) if reading is not None)
    return timezone.localtime(min(moments)).date()


def calibration_between(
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


def energy_since(ledger: EnergyLedger, last: MeterReadingRecord, now: datetime, factor: Decimal) -> EnergySince:
    seen = ledger.between(last.taken_at, now)
    shown = seen.amount.scaled(factor).rounded()
    return EnergySince(reading=last, seen=seen, shown=shown, meter=meter_now(last, shown))


def month_forecast(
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
        if record is not None and ledger.settled(record) and _seen_in_full(record.tally):
            days.append(record.tally.hourly)
    return days


def _seen_in_full(tally: EnergyTally) -> bool:
    coverage = tally.coverage
    return tally.hourly != NO_HOURS and coverage is not None and coverage >= FULL_COVERAGE
