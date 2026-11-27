from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from apps.core.domain.settings import SettingProblem
from apps.tariffs.domain.energy import HOURS, NO_ENERGY, ZERO, EnergyAmount, EnergyTally
from apps.tariffs.domain.tariff import Register, TariffBook

METER_READING = 'meter_reading'
KWH_MAX = Decimal('9999999.999')
NOTE_MAX_LENGTH = 200
BILLING_PERIOD = timedelta(days=30)
RECENT_PERIOD = timedelta(days=7)
SHORTEST_BASIS = timedelta(days=1)
HOUR = timedelta(hours=1)
FACTOR_STEP = Decimal('0.01')
FULL_COVERAGE = Decimal('0.95')
SECONDS_PER_HOUR = Decimal(3600)


class ForecastBasis(StrEnum):
    SINCE_READING = 'since_reading'
    LAST_7_DAYS = 'last_7_days'
    PERIOD_ENDED = 'period_ended'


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
    coverage: Decimal | None = None

    @property
    def seen_share(self) -> Decimal:
        return (self.seen_kwh / self.metered_kwh).quantize(FACTOR_STEP, rounding=ROUND_HALF_UP)

    @property
    def rough(self) -> bool:
        return self.coverage is None or self.coverage < FULL_COVERAGE


@dataclass(frozen=True, kw_only=True)
class EnergyForecast:
    amount: EnergyAmount
    period_end: datetime
    basis: ForecastBasis


def calibrate(previous: MeterReadingRecord, last: MeterReadingRecord, seen: EnergyTally) -> Calibration | None:
    metered = last.total_kwh - previous.total_kwh
    seen_kwh = seen.amount.total_kwh
    if metered <= ZERO or seen_kwh <= ZERO:
        return None

    return Calibration(
        factor=(metered / seen_kwh).quantize(FACTOR_STEP, rounding=ROUND_HALF_UP),
        metered_kwh=metered,
        seen_kwh=seen_kwh,
        since=previous.taken_at,
        until=last.taken_at,
        coverage=seen.coverage,
    )


def meter_now(last: MeterReadingRecord, since: EnergyAmount) -> MeterValues:
    return MeterValues(t1_kwh=last.t1_kwh + since.t1_kwh, t2_kwh=last.t2_kwh + since.t2_kwh)


def period_end(last: MeterReadingRecord) -> datetime:
    return last.taken_at + BILLING_PERIOD


def flat_profile(amount: EnergyAmount, span: timedelta) -> tuple[Decimal, ...] | None:
    if span < SHORTEST_BASIS:
        return None

    per_hour = amount.total_kwh * SECONDS_PER_HOUR / Decimal(int(span.total_seconds()))
    return (per_hour,) * HOURS


def forecast(
    last: MeterReadingRecord,
    now: datetime,
    *,
    so_far: EnergyAmount,
    profile: tuple[Decimal, ...],
    basis: ForecastBasis,
    book: TariffBook,
) -> EnergyForecast:
    end = period_end(last)
    return EnergyForecast(
        amount=so_far.plus(project_energy(book, profile, now, end)),
        period_end=end,
        basis=basis,
    )


def project_energy(book: TariffBook, profile: tuple[Decimal, ...], start: datetime, end: datetime) -> EnergyAmount:
    projected = NO_ENERGY
    for segment in book.segments(start, end):
        moment = segment.start
        while moment < segment.end:
            local = moment.astimezone(book.zone)
            chunk_end = min(segment.end, local.replace(minute=0, second=0, microsecond=0) + HOUR)
            energy = profile[local.hour] * Decimal(int((chunk_end - moment).total_seconds())) / SECONDS_PER_HOUR
            projected = projected.plus(
                EnergyAmount(
                    t1_kwh=energy if segment.register is Register.T1 else ZERO,
                    t2_kwh=ZERO if segment.register is Register.T1 else energy,
                    cost=ZERO if segment.price is None else energy * segment.price,
                ),
            )
            moment = chunk_end
    return projected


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
    if draft.taken_at > now.replace(second=0, microsecond=0):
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
