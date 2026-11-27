from decimal import Decimal

import pytest

from apps.power.domain.ev_detection import OpenEvCharge
from apps.power.domain.loads import LoadPhase
from apps.power.repositories.ev_charge import EvChargeRepository
from apps.telemetry.factories import JournalEntryFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def journaled_charges() -> None:
    for kind, phase, amps in (
        ('ev_charging_started', 'l3', '16.0'),
        ('ev_charging_started', 'l1', '35.5'),
        ('ev_charging_stopped', 'l3', '16.0'),
        ('load_shed', 'boiler-1f', '6.0'),
    ):
        JournalEntryFactory.create(kind=kind, subject=phase, payload={'phase': phase, 'amps': amps, 'before': '3.0'})


@pytest.mark.usefixtures('journaled_charges')
def test_open_charges_are_the_phases_whose_last_ev_entry_is_a_start() -> None:
    assert EvChargeRepository.open_charges() == (
        OpenEvCharge(phase=LoadPhase.L1, amps=Decimal('35.5'), before=Decimal('3.0')),
    )


def test_no_charge_is_open_without_ev_entries() -> None:
    assert EvChargeRepository.open_charges() == ()
