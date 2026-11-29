from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from apps.tariffs.domain.energy import HeaterReading, MinuteSample, PhasePlan
from apps.tariffs.repositories.energy_sample import EnergySampleRepository
from apps.telemetry.factories import SampleFactory

pytestmark = pytest.mark.django_db

START = datetime(2026, 11, 20, 3, 0, tzinfo=UTC)
FIRST = START + timedelta(seconds=42)
SECOND = START + timedelta(minutes=1, seconds=42)
PLAN = PhasePlan(
    clamped=('l1', 'l3'),
    estimated='l2',
    base_amps=Decimal('2.0'),
    plugs=('plug-boiler-2f',),
    units=(('heater-office', Decimal('8.7')),),
    floors=(('thermostat-bathroom-1f', Decimal('6.0')),),
    voltage=Decimal('230.0'),
)
CLAMPED_PLAN = replace(PLAN, estimated_until=START)


@pytest.fixture
def stored_samples() -> None:
    for metric, subject, value, at in (
        ('phase_current_mean', 'l1', 10.5, FIRST),
        ('phase_current_mean', 'l2', 0.4, FIRST),
        ('phase_current_mean', 'l3', 3.25, FIRST),
        ('phase_current_estimate', 'l2', 8.37, FIRST),
        ('plug_current', 'plug-boiler-2f', 6.02, FIRST),
        ('climate_unit_power', 'heater-office', 1.0, FIRST),
        ('climate_unit_setpoint', 'heater-office', 22.0, FIRST),
        ('climate_unit_temperature', 'heater-office', 21.0, FIRST),
        ('thermostat_power', 'thermostat-bathroom-1f', 1.0, FIRST),
        ('floor_setpoint', 'thermostat-bathroom-1f', 18.0, FIRST),
        ('floor_temperature', 'thermostat-bathroom-1f', 19.5, FIRST),
        ('plug_current', 'plug-boiler-1f', 6.0, FIRST),
        ('phase_current_mean', 'l1', 11.0, SECOND),
        ('climate_unit_power', 'heater-office', 0.0, SECOND),
        ('plug_current', 'plug-boiler-2f', 6.0, SECOND + timedelta(minutes=5)),
        ('phase_current_mean', 'l1', 9.0, START + timedelta(seconds=12)),
        ('phase_current_mean', 'l3', 2.0, START - timedelta(minutes=1)),
    ):
        SampleFactory.create(metric=metric, subject=subject, value=value, recorded_at=at)


@pytest.mark.usefixtures('stored_samples')
def test_minute_samples_group_each_series_of_the_plan_under_the_minute_it_covers() -> None:
    samples = EnergySampleRepository.minute_samples(START, START + timedelta(minutes=5), PLAN)

    assert samples == {
        START: MinuteSample(
            phases={'l1': Decimal('10.5'), 'l3': Decimal('3.25')},
            plugs={'plug-boiler-2f': Decimal('6.02')},
            units={'heater-office': HeaterReading(on=True, setpoint=Decimal('22.0'), temperature=Decimal('21.0'))},
            floors={
                'thermostat-bathroom-1f': HeaterReading(on=True, setpoint=Decimal('18.0'), temperature=Decimal('19.5')),
            },
        ),
        START + timedelta(minutes=1): MinuteSample(
            phases={'l1': Decimal('11.0')},
            units={'heater-office': HeaterReading(on=False, setpoint=None, temperature=None)},
        ),
    }


@pytest.mark.usefixtures('stored_samples')
def test_minute_samples_read_the_clamp_of_the_estimated_phase_once_the_estimate_has_an_end() -> None:
    samples = EnergySampleRepository.minute_samples(START, START + timedelta(minutes=1), CLAMPED_PLAN)

    assert samples[START].phases == {'l1': Decimal('10.5'), 'l2': Decimal('0.4'), 'l3': Decimal('3.25')}


@pytest.mark.usefixtures('stored_samples')
def test_a_capture_just_after_a_minute_starts_belongs_to_the_minute_before() -> None:
    samples = EnergySampleRepository.minute_samples(START - timedelta(minutes=1), START, PLAN)

    assert samples == {START - timedelta(minutes=1): MinuteSample(phases={'l1': Decimal('9.0')})}


@pytest.mark.usefixtures('stored_samples')
def test_first_minute_is_the_minute_the_oldest_current_of_a_clamped_phase_covers() -> None:
    assert EnergySampleRepository.first_minute(PLAN) == START - timedelta(minutes=2)
