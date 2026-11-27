from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from apps.tariffs.domain.energy import MinuteSample, PhasePlan
from apps.tariffs.repositories.energy_sample import EnergySampleRepository
from apps.telemetry.factories import SampleFactory

pytestmark = pytest.mark.django_db

START = datetime(2026, 11, 20, 3, 0, tzinfo=UTC)
FIRST = START + timedelta(seconds=12)
SECOND = START + timedelta(minutes=1, seconds=12)
PLAN = PhasePlan(
    clamped=('l1', 'l3'),
    estimated='l2',
    base_amps=Decimal('2.0'),
    plugs=('plug-boiler-2f',),
    units=(('heater-office', Decimal('8.7')),),
    voltage=Decimal('230.0'),
)


@pytest.fixture
def stored_samples() -> None:
    for metric, subject, value, at in (
        ('phase_current_mean', 'l1', 10.5, FIRST),
        ('phase_current_mean', 'l2', 0.4, FIRST),
        ('phase_current_mean', 'l3', 3.25, FIRST),
        ('phase_current_estimate', 'l2', 8.37, FIRST),
        ('plug_current', 'plug-boiler-2f', 6.02, FIRST),
        ('climate_unit_power', 'heater-office', 1.0, FIRST),
        ('plug_current', 'plug-boiler-1f', 6.0, FIRST),
        ('phase_current_mean', 'l1', 11.0, SECOND),
        ('climate_unit_power', 'heater-office', 0.0, SECOND),
        ('plug_current', 'plug-boiler-2f', 6.0, SECOND + timedelta(minutes=5)),
        ('phase_current_mean', 'l1', 9.0, START - timedelta(minutes=1)),
    ):
        SampleFactory.create(metric=metric, subject=subject, value=value, recorded_at=at)


@pytest.mark.usefixtures('stored_samples')
def test_minute_samples_group_the_series_of_the_plan_by_minute() -> None:
    samples = EnergySampleRepository.minute_samples(START, START + timedelta(minutes=5), PLAN)

    assert samples == {
        START: MinuteSample(
            phases={'l1': Decimal('10.5'), 'l3': Decimal('3.25')},
            estimate=Decimal('8.37'),
            plugs={'plug-boiler-2f': Decimal('6.02')},
            units={'heater-office': True},
        ),
        START + timedelta(minutes=1): MinuteSample(phases={'l1': Decimal('11.0')}, units={'heater-office': False}),
    }


@pytest.mark.usefixtures('stored_samples')
def test_first_sample_is_the_oldest_current_of_a_clamped_phase() -> None:
    assert EnergySampleRepository.first_sample_at(PLAN) == START - timedelta(minutes=1)
