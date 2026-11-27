from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.energy import EnergyAmount, EnergyTally, MinuteSample, PhasePlan, minute_amps, tally_energy
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule

MOSCOW = ZoneInfo('Europe/Moscow')
BARSOOM = PhasePlan(
    clamped=('l1', 'l3'),
    estimated='l2',
    base_amps=Decimal('2.0'),
    plugs=('plug-boiler-2f',),
    units=(('heater-office', Decimal('8.7')),),
    voltage=Decimal('230.0'),
)
CLAMPED = PhasePlan(clamped=('l1',), estimated=None, base_amps=Decimal('2.0'), plugs=(), units=(), voltage=Decimal(240))
BOOK = TariffBook(
    schedules=(
        TariffSchedule(
            name='Т1 6–10',
            valid_from=datetime(2026, 11, 27, tzinfo=MOSCOW),
            t1_price=Decimal('10.11'),
            t2_price=Decimal('4.61'),
            peaks=(PeakInterval(start=time(6), end=time(10)),),
        ),
    ),
    zone=MOSCOW,
)
PEAK = datetime(2026, 11, 28, 6, 0, tzinfo=MOSCOW)
MINUTE = timedelta(minutes=1)


@pytest.mark.parametrize(
    ('sample', 'amps'),
    [
        (MinuteSample(phases={'l1': Decimal('10.0'), 'l3': Decimal('5.0')}, estimate=Decimal('8.37')), '23.37'),
        (
            MinuteSample(
                phases={'l1': Decimal('10.0'), 'l3': Decimal('5.0')},
                plugs={'plug-boiler-2f': Decimal('6.0')},
                units={'heater-office': True},
            ),
            '31.7',
        ),
        (
            MinuteSample(
                phases={'l1': Decimal('10.0'), 'l3': Decimal('5.0')},
                plugs={'plug-boiler-2f': Decimal('0.1')},
                units={'heater-office': False},
            ),
            '17.1',
        ),
        (MinuteSample(phases={'l2': Decimal('0.4')}, estimate=Decimal('8.37')), None),
    ],
    ids=['estimate_of_the_guard', 'loads_that_report_themselves', 'base_current_alone', 'no_clamped_phase'],
)
def test_house_current_of_a_minute_adds_the_estimated_phase(sample: MinuteSample, amps: str | None) -> None:
    assert minute_amps(sample, BARSOOM) == (None if amps is None else Decimal(amps))


def test_house_without_an_estimated_phase_counts_its_clamps_alone() -> None:
    sample = MinuteSample(phases={'l1': Decimal('10.0'), 'l2': Decimal('0.4')}, estimate=Decimal('8.0'))

    assert minute_amps(sample, CLAMPED) == Decimal('10.0')


def test_energy_of_each_minute_counts_in_the_register_and_at_the_price_of_that_minute() -> None:
    samples = {
        PEAK - 2 * MINUTE: MinuteSample(phases={'l1': Decimal(25)}),
        PEAK: MinuteSample(phases={'l1': Decimal(25)}),
        PEAK + MINUTE: MinuteSample(phases={'l1': Decimal(50)}),
        PEAK + 5 * MINUTE: MinuteSample(phases={'l1': Decimal(25)}),
    }
    start, end = PEAK - 2 * MINUTE, PEAK + 2 * MINUTE

    tally = tally_energy(samples, CLAMPED, BOOK.segments(start, end), start=start, end=end)

    assert (tally, tally.coverage) == (
        EnergyTally(
            amount=EnergyAmount(t1_kwh=Decimal('0.3'), t2_kwh=Decimal('0.1'), cost=Decimal('3.494')),
            covered_minutes=3,
            span_minutes=4,
        ),
        Decimal('0.7500'),
    )


def test_amount_scales_and_rounds_to_the_meter_and_the_kopeck() -> None:
    amount = EnergyAmount(t1_kwh=Decimal('10.0'), t2_kwh=Decimal('20.0'), cost=Decimal('193.30'))

    assert amount.scaled(Decimal('1.22')).rounded() == EnergyAmount(
        t1_kwh=Decimal('12.200'),
        t2_kwh=Decimal('24.400'),
        cost=Decimal('235.83'),
    )
