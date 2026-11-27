from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.basis import EnergyBasis
from apps.tariffs.domain.energy import PhasePlan
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule

MOSCOW = ZoneInfo('Europe/Moscow')
PLAN = PhasePlan(
    clamped=('l1', 'l3'),
    estimated='l2',
    base_amps=Decimal('2.0'),
    plugs=('plug-boiler-2f',),
    units=(('heater-office', Decimal('8.7')),),
    floors=(('thermostat-bathroom-1f', Decimal('6.0')),),
    voltage=Decimal('230.0'),
)
DAY_NIGHT = TariffSchedule(
    name='День 7–23',
    valid_from=datetime(2022, 11, 14, tzinfo=MOSCOW),
    t1_price=Decimal('10.11'),
    t2_price=Decimal('4.61'),
    peaks=(PeakInterval(start=time(7), end=time(23)),),
)
MORNING_PEAK = TariffSchedule(
    name='Т1 6–10',
    valid_from=datetime(2026, 11, 27, 19, 22, tzinfo=MOSCOW),
    t1_price=Decimal('10.11'),
    t2_price=Decimal('4.61'),
    peaks=(PeakInterval(start=time(6), end=time(10)),),
)
BASIS = EnergyBasis(book=TariffBook(schedules=(DAY_NIGHT, MORNING_PEAK), zone=MOSCOW), plan=PLAN)
BEFORE_THE_CHANGE = date(2026, 11, 20)
DAY_OF_THE_CHANGE = date(2026, 11, 27)
AFTER_THE_CHANGE = date(2026, 11, 28)


@pytest.mark.parametrize(
    'changed',
    [
        replace(BASIS, plan=replace(PLAN, voltage=Decimal('220.0'))),
        replace(BASIS, plan=replace(PLAN, floors=())),
        replace(
            BASIS, book=replace(BASIS.book, schedules=(replace(DAY_NIGHT, t1_price=Decimal('11.00')), MORNING_PEAK))
        ),
    ],
    ids=['voltage', 'loads_of_the_estimated_phase', 'price_in_force'],
)
def test_basis_of_a_day_changes_with_what_its_energy_depends_on(changed: EnergyBasis) -> None:
    assert changed.day_key(BEFORE_THE_CHANGE) != BASIS.day_key(BEFORE_THE_CHANGE)


def test_a_schedule_added_for_a_later_day_leaves_the_basis_of_the_days_before_it() -> None:
    later = replace(MORNING_PEAK, valid_from=datetime(2026, 12, 15, tzinfo=MOSCOW), t1_price=Decimal('12.00'))
    added = replace(BASIS, book=replace(BASIS.book, schedules=(DAY_NIGHT, MORNING_PEAK, later)))

    assert [
        added.day_key(day) == BASIS.day_key(day)
        for day in (BEFORE_THE_CHANGE, DAY_OF_THE_CHANGE, AFTER_THE_CHANGE, date(2026, 12, 15))
    ] == [True, True, True, False]


def test_basis_ignores_the_name_of_a_schedule() -> None:
    renamed = replace(BASIS, book=replace(BASIS.book, schedules=(DAY_NIGHT, replace(MORNING_PEAK, name='Пик'))))

    assert renamed.day_key(AFTER_THE_CHANGE) == BASIS.day_key(AFTER_THE_CHANGE)
