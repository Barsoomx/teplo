from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.energy import (
    NO_HOURS,
    EnergyAmount,
    EnergyTally,
    HeaterReading,
    MinuteCover,
    MinuteSample,
    PhasePlan,
    mean_hours,
    minute_amps,
    minute_cover,
    tally_energy,
)
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule

MOSCOW = ZoneInfo('Europe/Moscow')
BARSOOM = PhasePlan(
    clamped=('l1', 'l3'),
    estimated='l2',
    base_amps=Decimal('2.0'),
    plugs=('plug-boiler-2f',),
    units=(('heater-office', Decimal('8.7')),),
    floors=(('thermostat-bathroom-1f', Decimal('6.0')),),
    voltage=Decimal('230.0'),
)
CLAMPED = PhasePlan(
    clamped=('l1',),
    estimated=None,
    base_amps=Decimal('2.0'),
    plugs=(),
    units=(),
    floors=(),
    voltage=Decimal(240),
)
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
CLAMPS = {'l1': Decimal('10.0'), 'l3': Decimal('5.0')}


def _heater(*, on: bool, setpoint: str, temperature: str | None) -> HeaterReading:
    return HeaterReading(
        on=on,
        setpoint=Decimal(setpoint),
        temperature=None if temperature is None else Decimal(temperature),
    )


@pytest.mark.parametrize(
    ('sample', 'amps'),
    [
        (
            MinuteSample(
                phases=CLAMPS,
                plugs={'plug-boiler-2f': Decimal('6.0')},
                units={'heater-office': _heater(on=True, setpoint='22', temperature='21')},
                floors={'thermostat-bathroom-1f': _heater(on=True, setpoint='18.0', temperature='17.5')},
            ),
            '37.7',
        ),
        (
            MinuteSample(
                phases=CLAMPS,
                plugs={'plug-boiler-2f': Decimal('0.1')},
                units={'heater-office': _heater(on=True, setpoint='22', temperature='22')},
                floors={'thermostat-bathroom-1f': _heater(on=True, setpoint='18.0', temperature='19.0')},
            ),
            '17.1',
        ),
        (
            MinuteSample(
                phases=CLAMPS,
                units={'heater-office': _heater(on=False, setpoint='22', temperature='18')},
                floors={'thermostat-bathroom-1f': _heater(on=True, setpoint='18.0', temperature=None)},
            ),
            '17.0',
        ),
        (MinuteSample(phases={'l1': Decimal('10.0')}), None),
        (MinuteSample(phases={'l2': Decimal('0.4')}), None),
    ],
    ids=[
        'heaters_below_their_setpoints_draw',
        'heaters_at_their_setpoints_idle',
        'heater_off_or_without_its_temperature_draws_nothing',
        'one_clamp_silent',
        'no_clamped_phase',
    ],
)
def test_house_current_of_a_minute_adds_the_parts_of_the_estimated_phase(
    sample: MinuteSample,
    amps: str | None,
) -> None:
    assert minute_amps(sample, BARSOOM) == (None if amps is None else Decimal(amps))


@pytest.mark.parametrize(
    ('phases', 'cover'),
    [
        (CLAMPS, MinuteCover.FULL),
        ({'l3': Decimal('5.0')}, MinuteCover.PARTIAL),
        ({'l2': Decimal('0.4')}, MinuteCover.NONE),
    ],
    ids=['every_clamp', 'one_clamp_silent', 'no_clamp'],
)
def test_a_minute_is_covered_only_when_every_clamp_reported(phases: dict[str, Decimal], cover: MinuteCover) -> None:
    assert minute_cover(MinuteSample(phases=phases), BARSOOM) is cover


def test_house_without_an_estimated_phase_counts_its_clamps_alone() -> None:
    sample = MinuteSample(phases={'l1': Decimal('10.0'), 'l2': Decimal('0.4')}, plugs={'plug': Decimal('8.0')})

    assert minute_amps(sample, CLAMPED) == Decimal('10.0')


def test_energy_of_each_minute_counts_in_the_register_at_the_price_and_in_the_hour_of_that_minute() -> None:
    samples = {
        PEAK - 2 * MINUTE: MinuteSample(phases={'l1': Decimal(25)}),
        PEAK: MinuteSample(phases={'l1': Decimal(25)}),
        PEAK + MINUTE: MinuteSample(phases={'l1': Decimal(50)}),
        PEAK + 5 * MINUTE: MinuteSample(phases={'l1': Decimal(25)}),
    }
    start, end = PEAK - 2 * MINUTE, PEAK + 2 * MINUTE

    tally = tally_energy(samples, CLAMPED, BOOK.segments(start, end), start=start, end=end, zone=MOSCOW)

    hourly = list(NO_HOURS)
    hourly[5], hourly[6] = Decimal('0.1'), Decimal('0.3')
    assert (tally, tally.coverage) == (
        EnergyTally(
            amount=EnergyAmount(t1_kwh=Decimal('0.3'), t2_kwh=Decimal('0.1'), cost=Decimal('3.494')),
            covered_minutes=3,
            span_minutes=4,
            hourly=tuple(hourly),
        ),
        Decimal('0.7500'),
    )


def test_minutes_with_a_silent_clamp_count_no_energy_and_show_as_partial() -> None:
    samples = {
        PEAK: MinuteSample(phases=CLAMPS),
        PEAK + MINUTE: MinuteSample(phases={'l3': Decimal('5.0')}),
    }

    tally = tally_energy(
        samples, BARSOOM, BOOK.segments(PEAK, PEAK + 4 * MINUTE), start=PEAK, end=PEAK + 4 * MINUTE, zone=MOSCOW
    )

    assert (tally.covered_minutes, tally.partial_minutes, tally.coverage, tally.partial_share) == (
        1,
        1,
        Decimal('0.2500'),
        Decimal('0.2500'),
    )


def test_amount_scales_and_rounds_to_the_meter_and_the_kopeck() -> None:
    amount = EnergyAmount(t1_kwh=Decimal('10.0'), t2_kwh=Decimal('20.0'), cost=Decimal('193.30'))

    assert amount.scaled(Decimal('1.22')).rounded() == EnergyAmount(
        t1_kwh=Decimal('12.200'),
        t2_kwh=Decimal('24.400'),
        cost=Decimal('235.83'),
    )


def test_profile_of_days_is_their_mean_energy_in_each_hour() -> None:
    first = tuple(Decimal(hour) for hour in range(24))
    second = tuple(Decimal(3 * hour) for hour in range(24))

    assert mean_hours([first, second]) == tuple(Decimal(2 * hour) for hour in range(24))
