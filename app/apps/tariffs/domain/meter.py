from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from apps.core.domain.settings import SettingProblem
from apps.tariffs.domain.energy import ZERO, EnergyAmount

METER_READING = 'meter_reading'
KWH_MAX = Decimal('9999999.999')
NOTE_MAX_LENGTH = 200
FUTURE_SLACK = timedelta(minutes=5)
BILLING_PERIOD = timedelta(days=30)
RECENT_PERIOD = timedelta(days=7)
SHORTEST_BASIS = timedelta(days=1)
DAY = timedelta(days=1)
FACTOR_STEP = Decimal('0.01')


class ForecastBasis(StrEnum):
    SINCE_READING = 'since_reading'
    LAST_7_DAYS = 'last_7_days'


@dataclass(frozen=True, kw_only=True)
class MeterReadingRecord:
    id: int | None
    taken_at: datetime
    t1_kwh: Decimal
    t2_kwh: Decimal
    note: str

    @property
    def total_kwh(self) -> Decimal:
        return self.t1_kwh + self.t2_kwh


@dataclass(frozen=True, kw_only=True)
class MeterReadingDraft:
    taken_at: datetime
    t1_kwh: Decimal
    t2_kwh: Decimal
    note: str


@dataclass(frozen=True, kw_only=True)
class MeterValues:
    t1_kwh: Decimal
    t2_kwh: Decimal


@dataclass(frozen=True, kw_only=True)
class Calibration:
    factor: Decimal
    metered_kwh: Decimal
    seen_kwh: Decimal
    since: datetime
    until: datetime

    @property
    def seen_share(self) -> Decimal:
        return (self.seen_kwh / self.metered_kwh).quantize(FACTOR_STEP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, kw_only=True)
class EnergyForecast:
    amount: EnergyAmount
    period_end: datetime
    basis: ForecastBasis


def calibrate(previous: MeterReadingRecord, last: MeterReadingRecord, seen: EnergyAmount) -> Calibration | None:
    metered = last.total_kwh - previous.total_kwh
    if metered <= ZERO or seen.total_kwh <= ZERO:
        return None

    return Calibration(
        factor=(metered / seen.total_kwh).quantize(FACTOR_STEP, rounding=ROUND_HALF_UP),
        metered_kwh=metered,
        seen_kwh=seen.total_kwh,
        since=previous.taken_at,
        until=last.taken_at,
    )


def meter_now(last: MeterReadingRecord, since: EnergyAmount) -> MeterValues:
    return MeterValues(t1_kwh=last.t1_kwh + since.t1_kwh, t2_kwh=last.t2_kwh + since.t2_kwh)


def forecast_basis(elapsed: timedelta) -> ForecastBasis:
    if SHORTEST_BASIS <= elapsed <= RECENT_PERIOD:
        return ForecastBasis.SINCE_READING

    return ForecastBasis.LAST_7_DAYS


def forecast(
    last: MeterReadingRecord,
    now: datetime,
    *,
    since: EnergyAmount,
    rate_amount: EnergyAmount,
    rate_span: timedelta,
    basis: ForecastBasis,
) -> EnergyForecast | None:
    if _seconds(rate_span) <= ZERO:
        return None

    period_end = last.taken_at + BILLING_PERIOD
    remaining = max(period_end - now, timedelta(0))
    return EnergyForecast(
        amount=since.plus(rate_amount.scaled(_seconds(remaining) / _seconds(rate_span))),
        period_end=period_end,
        basis=basis,
    )


def _seconds(span: timedelta) -> Decimal:
    return Decimal(int(span.total_seconds()))


def reading_problems(
    draft: MeterReadingDraft,
    readings: Sequence[MeterReadingRecord],
    now: datetime,
) -> tuple[SettingProblem, ...]:
    problems = [
        SettingProblem(field=name, code='out_of_range')
        for name, value in (('t1_kwh', draft.t1_kwh), ('t2_kwh', draft.t2_kwh))
        if not ZERO <= value <= KWH_MAX
    ]
    if len(draft.note) > NOTE_MAX_LENGTH:
        problems.append(SettingProblem(field='note', code='note_too_long'))
    if draft.taken_at > now + FUTURE_SLACK:
        problems.append(SettingProblem(field='taken_at', code='in_future'))
    if any(reading.taken_at == draft.taken_at for reading in readings):
        problems.append(SettingProblem(field='taken_at', code='reading_taken'))
    if problems:
        return tuple(problems)

    return _order_problems(draft, readings)


def _order_problems(draft: MeterReadingDraft, readings: Sequence[MeterReadingRecord]) -> tuple[SettingProblem, ...]:
    before = max((reading for reading in readings if reading.taken_at < draft.taken_at), key=_taken, default=None)
    after = min((reading for reading in readings if reading.taken_at > draft.taken_at), key=_taken, default=None)
    problems: list[SettingProblem] = []
    for name in ('t1_kwh', 't2_kwh'):
        value = getattr(draft, name)
        if before is not None and value < getattr(before, name):
            problems.append(SettingProblem(field=name, code='below_previous_reading'))
        elif after is not None and value > getattr(after, name):
            problems.append(SettingProblem(field=name, code='above_next_reading'))
    return tuple(problems)


def _taken(reading: MeterReadingRecord) -> datetime:
    return reading.taken_at
