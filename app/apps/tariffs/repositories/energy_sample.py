from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from apps.tariffs.domain.energy import MinuteSample, PhasePlan
from apps.telemetry.models import Sample

PHASE_CURRENT_MEAN = 'phase_current_mean'
PHASE_CURRENT_ESTIMATE = 'phase_current_estimate'
PLUG_CURRENT = 'plug_current'
CLIMATE_UNIT_POWER = 'climate_unit_power'
UNIT_ON_AT_LEAST = 0.5

Series = dict[datetime, dict[str, float]]


class EnergySampleRepository:
    @staticmethod
    def minute_samples(start: datetime, end: datetime, plan: PhasePlan) -> dict[datetime, MinuteSample]:
        phases = _series(PHASE_CURRENT_MEAN, plan.clamped, start, end)
        estimates = _series(PHASE_CURRENT_ESTIMATE, () if plan.estimated is None else (plan.estimated,), start, end)
        plugs = _series(PLUG_CURRENT, plan.plugs, start, end)
        units = _series(CLIMATE_UNIT_POWER, tuple(slug for slug, _amps in plan.units), start, end)
        return {
            minute: MinuteSample(
                phases=_decimals(values),
                estimate=_estimate(estimates.get(minute, {}), plan.estimated),
                plugs=_decimals(plugs.get(minute, {})),
                units={slug: value >= UNIT_ON_AT_LEAST for slug, value in units.get(minute, {}).items()},
            )
            for minute, values in phases.items()
        }

    @staticmethod
    def first_sample_at(plan: PhasePlan) -> datetime | None:
        firsts = [
            first
            for first in (
                Sample.objects.filter(metric=PHASE_CURRENT_MEAN, subject=subject)
                .order_by('recorded_at')
                .values_list('recorded_at', flat=True)
                .first()
                for subject in plan.clamped
            )
            if first is not None
        ]
        return min(firsts, default=None)


def _series(metric: str, subjects: Iterable[str], start: datetime, end: datetime) -> Series:
    wanted = tuple(subjects)
    series: Series = defaultdict(dict)
    if not wanted:
        return series

    rows = Sample.objects.filter(
        metric=metric,
        subject__in=wanted,
        recorded_at__gte=start,
        recorded_at__lt=end,
    ).values_list('subject', 'value', 'recorded_at')
    for subject, value, recorded_at in rows:
        series[recorded_at.replace(second=0, microsecond=0)][subject] = value
    return series


def _decimals(values: dict[str, float]) -> dict[str, Decimal]:
    return {subject: Decimal(str(value)) for subject, value in values.items()}


def _estimate(values: dict[str, float], phase: str | None) -> Decimal | None:
    if phase is None or phase not in values:
        return None

    return Decimal(str(values[phase]))
