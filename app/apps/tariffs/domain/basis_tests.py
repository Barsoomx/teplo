from dataclasses import replace
from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.basis import EnergyBasis, energy_basis
from apps.tariffs.domain.energy import PhasePlan
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule

MOSCOW = ZoneInfo('Europe/Moscow')
PLAN = PhasePlan(
    clamped=('l1', 'l3'),
    estimated='l2',
    base_amps=Decimal('2.0'),
    plugs=('plug-boiler-2f',),
    units=(('heater-office', Decimal('8.7')),),
    voltage=Decimal('230.0'),
)
SCHEDULE = TariffSchedule(
    name='Т1 6–10',
    valid_from=datetime(2026, 11, 27, tzinfo=MOSCOW),
    t1_price=Decimal('10.11'),
    t2_price=Decimal('4.61'),
    peaks=(PeakInterval(start=time(6), end=time(10)),),
)
BOOK = TariffBook(schedules=(SCHEDULE,), zone=MOSCOW)


@pytest.mark.parametrize(
    ('plan', 'book'),
    [
        (replace(PLAN, voltage=Decimal('220.0')), BOOK),
        (replace(PLAN, base_amps=Decimal('2.5')), BOOK),
        (PLAN, replace(BOOK, schedules=(replace(SCHEDULE, t1_price=Decimal('11.00')),))),
        (PLAN, replace(BOOK, schedules=(replace(SCHEDULE, peaks=(PeakInterval(start=time(7), end=time(10)),)),))),
    ],
    ids=['voltage', 'base_current', 'price', 'peak_hours'],
)
def test_basis_changes_with_what_the_energy_of_a_day_depends_on(plan: PhasePlan, book: TariffBook) -> None:
    assert energy_basis(plan, book) != energy_basis(PLAN, BOOK)


def test_basis_ignores_the_name_of_a_schedule() -> None:
    renamed = replace(BOOK, schedules=(replace(SCHEDULE, name='Пик'),))

    assert EnergyBasis.of(renamed, PLAN).key == EnergyBasis.of(BOOK, PLAN).key
