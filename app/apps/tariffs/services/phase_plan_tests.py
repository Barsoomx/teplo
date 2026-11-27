from decimal import Decimal

import pytest

from apps.power.domain.loads import LoadPhase
from apps.power.factories import LoadSettingsFactory, PlugLoadFactory, SourceLoadFactory, ZoneLoadFactory
from apps.tariffs.domain.energy import PhasePlan
from apps.tariffs.services.phase_plan import PhasePlanReader

pytestmark = pytest.mark.django_db


@pytest.fixture
def estimated_house() -> None:
    LoadSettingsFactory.create(
        estimated_phase='l2', estimated_base_amps=Decimal('2.5'), nominal_voltage=Decimal('225.0')
    )
    PlugLoadFactory.create(device__slug='plug-boiler-2f', phase=LoadPhase.L2)
    PlugLoadFactory.create(device__slug='plug-boiler-1f', phase=LoadPhase.L1)
    SourceLoadFactory.create(
        heat_source__device__slug='heater-office', heat_source__rated_watts=2000, phase=LoadPhase.L2
    )
    ZoneLoadFactory.create(zone__thermostat__slug='thermostat-bathroom-1f', phase=LoadPhase.L2)
    ZoneLoadFactory.create(zone__thermostat__slug='thermostat-kitchen', phase=LoadPhase.L1)


@pytest.fixture
def clamped_house() -> None:
    LoadSettingsFactory.create()
    PlugLoadFactory.create(device__slug='plug-water-heater', phase=LoadPhase.L2)


@pytest.mark.usefixtures('estimated_house')
def test_plan_counts_the_clamped_phases_and_the_loads_on_the_estimated_phase() -> None:
    assert PhasePlanReader.init().plan() == PhasePlan(
        clamped=('l1', 'l3'),
        estimated='l2',
        base_amps=Decimal('2.5'),
        plugs=('plug-boiler-2f',),
        units=(('heater-office', Decimal('8.7')),),
        floors=(('thermostat-bathroom-1f', Decimal('6.0')),),
        voltage=Decimal('225.0'),
    )


@pytest.mark.usefixtures('clamped_house')
def test_plan_of_a_house_with_every_clamp_reads_the_three_phases() -> None:
    assert PhasePlanReader.init().plan() == PhasePlan(
        clamped=('l1', 'l2', 'l3'),
        estimated=None,
        base_amps=Decimal('2.0'),
        plugs=(),
        units=(),
        floors=(),
        voltage=Decimal('230.0'),
    )
