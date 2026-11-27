from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.climate.domain.floor_policy import ThermostatTarget
from apps.climate.domain.modes import ZoneKind
from apps.climate.domain.peak_hold import PeakHold, peak_held_target
from apps.climate.domain.zone import AirTargets, ComfortWindow, FloorSetpoints, ZoneSettings

PEAK_ENDS = datetime(2026, 11, 28, 10, 0, tzinfo=ZoneInfo('Europe/Moscow'))
HELD = PeakHold(until=PEAK_ENDS, live=True)
WATCHED = PeakHold(until=PEAK_ENDS, live=False)
BATHROOM = ZoneSettings(
    slug='bathroom-1f',
    name='Санузел 1 этаж',
    kind=ZoneKind.FLOOR,
    thermostat_slug='thermostat-bathroom-1f',
    air_sensor_slug=None,
    heating_enabled=True,
    live_control=True,
    air_control_live=False,
    setpoints=FloorSetpoints(
        comfort=Decimal('30.0'),
        night=Decimal('22.0'),
        boost=Decimal('30.0'),
        idle=Decimal('18.0'),
        limit=Decimal('30.0'),
    ),
    air_targets=AirTargets(comfort=Decimal('22.0'), night=Decimal('19.5')),
    preheat_lead=timedelta(hours=3),
    windows=(ComfortWindow(weekday=4, start=time(6, 30), end=time(23, 30)),),
    boost_until=None,
    last_command_at=None,
    last_dry_run_at=None,
    last_air_dry_run_at=None,
)


@pytest.mark.parametrize(
    ('target', 'peak', 'expected'),
    [
        (Decimal('30.0'), HELD, Decimal('18.0')),
        (Decimal('16.0'), HELD, Decimal('16.0')),
        (Decimal('30.0'), WATCHED, Decimal('30.0')),
        (Decimal('30.0'), None, Decimal('30.0')),
    ],
    ids=['held_down_to_idle', 'never_raised', 'watched_only', 'no_peak'],
)
def test_peak_only_lowers_a_powered_floor_to_its_idle_setpoint(
    target: Decimal,
    peak: PeakHold | None,
    expected: Decimal,
) -> None:
    held = peak_held_target(BATHROOM, ThermostatTarget(power=True, setpoint=target), peak)

    assert held == ThermostatTarget(power=True, setpoint=expected)


def test_peak_leaves_a_floor_switched_off() -> None:
    off = ThermostatTarget(power=False, setpoint=None)

    assert peak_held_target(BATHROOM, off, HELD) == off


@pytest.mark.parametrize(
    ('peak', 'now', 'over'),
    [
        (HELD, PEAK_ENDS - timedelta(seconds=1), False),
        (HELD, PEAK_ENDS, True),
        (PeakHold(until=None, live=True), PEAK_ENDS + timedelta(days=3), False),
    ],
    ids=['before_its_end', 'at_its_end', 'without_an_end'],
)
def test_peak_is_over_once_its_end_has_come(peak: PeakHold, now: datetime, over: bool) -> None:
    assert peak.over(now) is over
