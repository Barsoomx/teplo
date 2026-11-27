from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from apps.tariffs.domain.energy import HALF_MINUTE, HeaterReading, MinuteSample, PhasePlan
from apps.telemetry.models import Sample

PHASE_CURRENT_MEAN = 'phase_current_mean'
PLUG_CURRENT = 'plug_current'
CLIMATE_UNIT_POWER = 'climate_unit_power'
CLIMATE_UNIT_SETPOINT = 'climate_unit_setpoint'
CLIMATE_UNIT_TEMPERATURE = 'climate_unit_temperature'
THERMOSTAT_POWER = 'thermostat_power'
FLOOR_SETPOINT = 'floor_setpoint'
FLOOR_TEMPERATURE = 'floor_temperature'
ON_AT_LEAST = 0.5

Series = dict[datetime, dict[str, float]]


class EnergySampleRepository:
    @staticmethod
    def minute_samples(start: datetime, end: datetime, plan: PhasePlan) -> dict[datetime, MinuteSample]:
        units = tuple(slug for slug, _amps in plan.units)
        floors = tuple(slug for slug, _amps in plan.floors)
        phases = _series(PHASE_CURRENT_MEAN, plan.clamped, start, end)
        plugs = _series(PLUG_CURRENT, plan.plugs, start, end)
        unit_readings = _heaters(
            _series(CLIMATE_UNIT_POWER, units, start, end),
            _series(CLIMATE_UNIT_SETPOINT, units, start, end),
            _series(CLIMATE_UNIT_TEMPERATURE, units, start, end),
        )
        floor_readings = _heaters(
            _series(THERMOSTAT_POWER, floors, start, end),
            _series(FLOOR_SETPOINT, floors, start, end),
            _series(FLOOR_TEMPERATURE, floors, start, end),
        )
        return {
            minute: MinuteSample(
                phases=_decimals(values),
                plugs=_decimals(plugs.get(minute, {})),
                units=unit_readings.get(minute, {}),
                floors=floor_readings.get(minute, {}),
            )
            for minute, values in phases.items()
        }

    @staticmethod
    def first_minute(plan: PhasePlan) -> datetime | None:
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
        return None if not firsts else _minute(min(firsts))


def _series(metric: str, subjects: Iterable[str], start: datetime, end: datetime) -> Series:
    wanted = tuple(subjects)
    series: Series = defaultdict(dict)
    if not wanted:
        return series

    rows = Sample.objects.filter(
        metric=metric,
        subject__in=wanted,
        recorded_at__gte=start + HALF_MINUTE,
        recorded_at__lt=end + HALF_MINUTE,
    ).values_list('subject', 'value', 'recorded_at')
    for subject, value, recorded_at in rows:
        series[_minute(recorded_at)][subject] = value
    return series


def _minute(recorded_at: datetime) -> datetime:
    return (recorded_at - HALF_MINUTE).replace(second=0, microsecond=0)


def _heaters(power: Series, setpoints: Series, temperatures: Series) -> dict[datetime, dict[str, HeaterReading]]:
    readings: dict[datetime, dict[str, HeaterReading]] = defaultdict(dict)
    for minute, values in power.items():
        for slug, on in values.items():
            readings[minute][slug] = HeaterReading(
                on=on >= ON_AT_LEAST,
                setpoint=_decimal(setpoints.get(minute, {}).get(slug)),
                temperature=_decimal(temperatures.get(minute, {}).get(slug)),
            )
    return readings


def _decimals(values: dict[str, float]) -> dict[str, Decimal]:
    return {subject: Decimal(str(value)) for subject, value in values.items()}


def _decimal(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value))
