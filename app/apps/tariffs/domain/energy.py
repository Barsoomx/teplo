from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta, tzinfo
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from apps.tariffs.domain.tariff import Register, SegmentIndex, TariffSegment

MINUTE = timedelta(minutes=1)
HALF_MINUTE = timedelta(seconds=30)
HOURS = 24
WATTS_PER_KILOWATT = Decimal(1000)
MINUTES_PER_HOUR = Decimal(60)
KWH_STEP = Decimal('0.001')
COST_STEP = Decimal('0.01')
SHARE_STEP = Decimal('0.0001')
ZERO = Decimal(0)
NO_HOURS = (ZERO,) * HOURS
ENERGY_RULE = 'minute-mid;all-clamps;parts-by-setpoint'


class MinuteCover(StrEnum):
    FULL = 'full'
    PARTIAL = 'partial'
    NONE = 'none'


@dataclass(frozen=True, kw_only=True)
class Measurement:
    clamped: tuple[str, ...]
    estimated: str | None


@dataclass(frozen=True, kw_only=True)
class PhasePlan:
    clamped: tuple[str, ...]
    estimated: str | None
    base_amps: Decimal
    plugs: tuple[str, ...]
    units: tuple[tuple[str, Decimal], ...]
    floors: tuple[tuple[str, Decimal], ...]
    voltage: Decimal
    estimated_until: datetime | None = None

    @property
    def metered(self) -> tuple[str, ...]:
        if self.estimated is None or self.estimated_until is None:
            return self.clamped

        return tuple(sorted((*self.clamped, self.estimated)))

    def measurement_at(self, moment: datetime) -> Measurement:
        if self.estimated is None or (self.estimated_until is not None and moment >= self.estimated_until):
            return Measurement(clamped=self.metered, estimated=None)

        return Measurement(clamped=self.clamped, estimated=self.estimated)

    def key_between(self, start: datetime, end: datetime) -> str:
        until = self.estimated_until
        if self.estimated is None or until is None or end <= until:
            return self.key

        clamped = replace(
            self,
            clamped=self.metered,
            estimated=None,
            plugs=(),
            units=(),
            floors=(),
            estimated_until=None,
        ).key
        if start >= until:
            return clamped

        return '>'.join((self.key, until.astimezone(UTC).isoformat(), clamped))

    @property
    def key(self) -> str:
        return '|'.join(
            (
                ENERGY_RULE,
                ','.join(self.clamped),
                self.estimated or '',
                str(self.base_amps),
                ','.join(self.plugs),
                ','.join(f'{slug}={amps}' for slug, amps in self.units),
                ','.join(f'{slug}={amps}' for slug, amps in self.floors),
                str(self.voltage),
            ),
        )


@dataclass(frozen=True, kw_only=True)
class HeaterReading:
    on: bool
    setpoint: Decimal | None
    temperature: Decimal | None

    @property
    def heats(self) -> bool:
        if not self.on or self.setpoint is None or self.temperature is None:
            return False

        return self.temperature < self.setpoint


@dataclass(frozen=True, kw_only=True)
class MinuteSample:
    phases: Mapping[str, Decimal] = field(default_factory=dict)
    plugs: Mapping[str, Decimal] = field(default_factory=dict)
    units: Mapping[str, HeaterReading] = field(default_factory=dict)
    floors: Mapping[str, HeaterReading] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class EnergyAmount:
    t1_kwh: Decimal
    t2_kwh: Decimal
    cost: Decimal

    @property
    def total_kwh(self) -> Decimal:
        return self.t1_kwh + self.t2_kwh

    def plus(self, other: 'EnergyAmount') -> 'EnergyAmount':
        return EnergyAmount(
            t1_kwh=self.t1_kwh + other.t1_kwh,
            t2_kwh=self.t2_kwh + other.t2_kwh,
            cost=self.cost + other.cost,
        )

    def scaled(self, factor: Decimal) -> 'EnergyAmount':
        return EnergyAmount(t1_kwh=self.t1_kwh * factor, t2_kwh=self.t2_kwh * factor, cost=self.cost * factor)

    def rounded(self) -> 'EnergyAmount':
        return EnergyAmount(t1_kwh=kwh(self.t1_kwh), t2_kwh=kwh(self.t2_kwh), cost=rubles(self.cost))


NO_ENERGY = EnergyAmount(t1_kwh=ZERO, t2_kwh=ZERO, cost=ZERO)


@dataclass(frozen=True, kw_only=True)
class EnergyTally:
    amount: EnergyAmount
    covered_minutes: int
    span_minutes: int
    partial_minutes: int = 0
    hourly: tuple[Decimal, ...] = NO_HOURS

    @property
    def coverage(self) -> Decimal | None:
        return _share(self.covered_minutes, self.span_minutes)

    @property
    def partial_share(self) -> Decimal | None:
        return _share(self.partial_minutes, self.span_minutes)

    def plus(self, other: 'EnergyTally') -> 'EnergyTally':
        return EnergyTally(
            amount=self.amount.plus(other.amount),
            covered_minutes=self.covered_minutes + other.covered_minutes,
            span_minutes=self.span_minutes + other.span_minutes,
            partial_minutes=self.partial_minutes + other.partial_minutes,
            hourly=tuple(mine + theirs for mine, theirs in zip(self.hourly, other.hourly, strict=True)),
        )


NO_TALLY = EnergyTally(amount=NO_ENERGY, covered_minutes=0, span_minutes=0)


def uncovered(start: datetime, end: datetime) -> EnergyTally:
    return EnergyTally(amount=NO_ENERGY, covered_minutes=0, span_minutes=_minutes(start, end))


def minute_cover(sample: MinuteSample, plan: PhasePlan, minute: datetime) -> MinuteCover:
    return _cover(sample, plan.measurement_at(minute))


def minute_amps(sample: MinuteSample, plan: PhasePlan, minute: datetime) -> Decimal | None:
    measurement = plan.measurement_at(minute)
    if _cover(sample, measurement) is not MinuteCover.FULL:
        return None

    clamped = sum((sample.phases[phase] for phase in measurement.clamped), ZERO)
    return clamped if measurement.estimated is None else clamped + _estimated_amps(sample, plan)


def _estimated_amps(sample: MinuteSample, plan: PhasePlan) -> Decimal:
    plugs = sum((sample.plugs.get(slug, ZERO) for slug in plan.plugs), ZERO)
    return plan.base_amps + plugs + _heating(sample.units, plan.units) + _heating(sample.floors, plan.floors)


def tally_energy(
    samples: Mapping[datetime, MinuteSample],
    plan: PhasePlan,
    segments: tuple[TariffSegment, ...],
    *,
    start: datetime,
    end: datetime,
    zone: tzinfo,
) -> EnergyTally:
    index = SegmentIndex.init(segments)
    t1 = t2 = cost = ZERO
    covered = partial = 0
    hourly = list(NO_HOURS)
    for minute, sample in samples.items():
        if not start <= minute < end:
            continue

        cover = minute_cover(sample, plan, minute)
        if cover is MinuteCover.PARTIAL:
            partial += 1
        amps = minute_amps(sample, plan, minute)
        if amps is None:
            continue

        covered += 1
        energy = amps * plan.voltage / WATTS_PER_KILOWATT / MINUTES_PER_HOUR
        hourly[minute.astimezone(zone).hour] += energy
        segment = index.at(minute)
        if segment is not None and segment.register is Register.T1:
            t1 += energy
        else:
            t2 += energy
        if segment is not None and segment.price is not None:
            cost += energy * segment.price
    return EnergyTally(
        amount=EnergyAmount(t1_kwh=t1, t2_kwh=t2, cost=cost),
        covered_minutes=covered,
        span_minutes=_minutes(start, end),
        partial_minutes=partial,
        hourly=tuple(hourly),
    )


def mean_hours(days: Sequence[tuple[Decimal, ...]]) -> tuple[Decimal, ...]:
    if not days:
        return NO_HOURS

    return tuple(sum((day[hour] for day in days), ZERO) / len(days) for hour in range(HOURS))


def kwh(value: Decimal) -> Decimal:
    return value.quantize(KWH_STEP, rounding=ROUND_HALF_UP)


def rubles(value: Decimal) -> Decimal:
    return value.quantize(COST_STEP, rounding=ROUND_HALF_UP)


def share(value: Decimal) -> Decimal:
    return value.quantize(SHARE_STEP, rounding=ROUND_HALF_UP)


def _cover(sample: MinuteSample, measurement: Measurement) -> MinuteCover:
    present = sum(1 for phase in measurement.clamped if phase in sample.phases)
    if present == 0:
        return MinuteCover.NONE

    return MinuteCover.FULL if present == len(measurement.clamped) else MinuteCover.PARTIAL


def _heating(readings: Mapping[str, HeaterReading], amps: Sequence[tuple[str, Decimal]]) -> Decimal:
    return sum((current for slug, current in amps if slug in readings and readings[slug].heats), ZERO)


def _share(part: int, whole: int) -> Decimal | None:
    if whole <= 0:
        return None

    return share(Decimal(part) / Decimal(whole))


def _minutes(start: datetime, end: datetime) -> int:
    return max(0, int((end - start) / MINUTE))
