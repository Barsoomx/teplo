from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from apps.tariffs.domain.tariff import Register, SegmentIndex, TariffSegment

MINUTE = timedelta(minutes=1)
WATTS_PER_KILOWATT = Decimal(1000)
MINUTES_PER_HOUR = Decimal(60)
KWH_STEP = Decimal('0.001')
COST_STEP = Decimal('0.01')
SHARE_STEP = Decimal('0.0001')
ZERO = Decimal(0)


@dataclass(frozen=True, kw_only=True)
class PhasePlan:
    clamped: tuple[str, ...]
    estimated: str | None
    base_amps: Decimal
    plugs: tuple[str, ...]
    units: tuple[tuple[str, Decimal], ...]
    voltage: Decimal

    @property
    def key(self) -> str:
        units = ','.join(f'{slug}={amps}' for slug, amps in self.units)
        return '|'.join(
            (
                ','.join(self.clamped),
                self.estimated or '',
                str(self.base_amps),
                ','.join(self.plugs),
                units,
                str(self.voltage),
            ),
        )


@dataclass(frozen=True, kw_only=True)
class MinuteSample:
    phases: Mapping[str, Decimal] = field(default_factory=dict)
    estimate: Decimal | None = None
    plugs: Mapping[str, Decimal] = field(default_factory=dict)
    units: Mapping[str, bool] = field(default_factory=dict)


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

    @property
    def coverage(self) -> Decimal | None:
        if self.span_minutes <= 0:
            return None

        return share(Decimal(self.covered_minutes) / Decimal(self.span_minutes))

    def plus(self, other: 'EnergyTally') -> 'EnergyTally':
        return EnergyTally(
            amount=self.amount.plus(other.amount),
            covered_minutes=self.covered_minutes + other.covered_minutes,
            span_minutes=self.span_minutes + other.span_minutes,
        )


NO_TALLY = EnergyTally(amount=NO_ENERGY, covered_minutes=0, span_minutes=0)


def minute_amps(sample: MinuteSample, plan: PhasePlan) -> Decimal | None:
    measured = [sample.phases[phase] for phase in plan.clamped if phase in sample.phases]
    if not measured:
        return None

    return sum(measured, ZERO) + estimated_amps(sample, plan)


def estimated_amps(sample: MinuteSample, plan: PhasePlan) -> Decimal:
    if plan.estimated is None:
        return ZERO

    if sample.estimate is not None:
        return sample.estimate

    plugs = sum((sample.plugs.get(slug, ZERO) for slug in plan.plugs), ZERO)
    units = sum((amps for slug, amps in plan.units if sample.units.get(slug, False)), ZERO)
    return plan.base_amps + plugs + units


def tally_energy(
    samples: Mapping[datetime, MinuteSample],
    plan: PhasePlan,
    segments: tuple[TariffSegment, ...],
    *,
    start: datetime,
    end: datetime,
) -> EnergyTally:
    index = SegmentIndex.init(segments)
    t1 = t2 = cost = ZERO
    covered = 0
    for minute, sample in samples.items():
        if not start <= minute < end:
            continue

        amps = minute_amps(sample, plan)
        if amps is None:
            continue

        covered += 1
        energy = amps * plan.voltage / WATTS_PER_KILOWATT / MINUTES_PER_HOUR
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
        span_minutes=max(0, int((end - start) / MINUTE)),
    )


def kwh(value: Decimal) -> Decimal:
    return value.quantize(KWH_STEP, rounding=ROUND_HALF_UP)


def rubles(value: Decimal) -> Decimal:
    return value.quantize(COST_STEP, rounding=ROUND_HALF_UP)


def share(value: Decimal) -> Decimal:
    return value.quantize(SHARE_STEP, rounding=ROUND_HALF_UP)
