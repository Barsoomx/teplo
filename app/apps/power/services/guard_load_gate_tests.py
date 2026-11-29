import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from apps.climate.domain.drive import StartAnswer, ZoneStart
from apps.climate.domain.fast_source import SourceStart
from apps.core.stubs import MonotonicClockStub
from apps.power.domain.control import NO_ESTIMATE, EstimateSettings, LoadControl, PhaseThresholds
from apps.power.domain.events import StartWouldWaitDryRun
from apps.power.domain.guard import GuardLoads, GuardState, SeenReading, ShedState
from apps.power.domain.load_status import thermostat_reading
from apps.power.domain.loads import MEASURED_PHASES, LoadKind, LoadPhase, LoadRecord, ShedReason
from apps.power.domain.meter_watch import MeterWatch
from apps.power.domain.phase_watch import OverloadWatch, PhaseWatch
from apps.power.domain.shedding import Shed
from apps.power.domain.start_gate import StartRefusal
from apps.power.services.guard_book import GuardBook
from apps.power.services.guard_load_gate import GuardLoadGate

AT = 1000.0
NOW = datetime(2026, 11, 2, 3, 30, tzinfo=UTC)
ESTIMATING_L2 = EstimateSettings(phase=LoadPhase.L2, base_amps=Decimal('2.0'))
THRESHOLDS = PhaseThresholds(
    start_ceiling=Decimal('20.0'),
    shed=Decimal('24.0'),
    shed_hold=timedelta(seconds=3),
    restore=Decimal('18.0'),
    restore_hold=timedelta(minutes=2),
    shed_interval=timedelta(seconds=1),
    restore_interval=timedelta(minutes=1),
    start_interval=timedelta(seconds=30),
    meter_lost_after=timedelta(seconds=60),
)
KITCHEN = LoadRecord(
    slug='kitchen',
    name='Кухня',
    kind=LoadKind.ZONE,
    zone_slug='kitchen',
    device_slug='thermostat-kitchen',
    priority=5,
    phase=LoadPhase.L2,
    nominal_amps=Decimal('8.0'),
    learned=None,
    live=True,
    shed=None,
)
LIVING_ROOM = replace(
    KITCHEN,
    slug='living-room',
    name='Гостиная',
    zone_slug='living-room',
    device_slug='thermostat-living-room',
    priority=7,
)
HALLWAY = replace(
    KITCHEN,
    slug='hallway',
    name='Коридор',
    zone_slug='hallway',
    device_slug='thermostat-hallway',
    priority=4,
)
BOILER = LoadRecord(
    slug='boiler-1f',
    name='Бойлер 1 этаж',
    kind=LoadKind.PLUG,
    zone_slug=None,
    device_slug='plug-boiler-1f',
    priority=1,
    phase=LoadPhase.L2,
    nominal_amps=Decimal('6.0'),
    learned=None,
    live=True,
    shed=None,
)
CONVECTOR = replace(
    BOILER,
    slug='convector-office',
    name='Конвектор: кабинет',
    kind=LoadKind.SOURCE,
    device_slug='heater-office',
    priority=8,
    nominal_amps=None,
    source_slug='convector-office',
    write_interval=timedelta(minutes=5),
    rated_amps=Decimal('8.7'),
)
CONVECTOR_START = SourceStart(source='convector-office', writes_live=True)
FRESH = MeterWatch(seen=True, stale_since=None)
LOST = MeterWatch(seen=True, stale_since=AT - 60)
KITCHEN_START = ZoneStart(zone='kitchen', writes_live=True)
GRANTED = StartAnswer(granted=True, note=None)
WAITS = StartAnswer(granted=False, note=None)
HALLWAY_HEATING = SeenReading(
    polled_at=NOW,
    reading=thermostat_reading(
        power=True,
        heating=True,
        setpoint=Decimal('28.0'),
        floor_temperature=Decimal('24.5'),
        read_at=AT - 5,
    ),
)


def _remember(
    book: GuardBook,
    *,
    management_live: bool,
    meter: MeterWatch = FRESH,
    l2: str = '10.0',
    readings: dict[str, SeenReading] | None = None,
    shedding: ShedState | None = None,
    silent: frozenset[LoadPhase] | None = None,
    overloaded: frozenset[LoadPhase] = frozenset(),
    calming: frozenset[LoadPhase] = frozenset(),
    last_l2: str | None = None,
    estimate: EstimateSettings = NO_ESTIMATE,
    live_sources: frozenset[str] = frozenset({'convector-office'}),
) -> None:
    loads = GuardLoads(
        records=(BOILER, HALLWAY, KITCHEN, LIVING_ROOM, CONVECTOR),
        control=LoadControl(
            live=management_live,
            thresholds=THRESHOLDS,
            default_amps=Decimal('6.0'),
            estimate=estimate,
        ),
        live_zones=frozenset({'hallway', 'kitchen', 'living-room'}),
        meter='phase-meter',
        read_at=AT,
        live_sources=live_sources,
    )
    started = GuardState.started(loads, AT)
    measured = {LoadPhase.L1: Decimal('8.0'), LoadPhase.L2: Decimal(l2), LoadPhase.L3: Decimal('4.0')}
    unread = _unread(meter) if silent is None else silent
    currents = {phase: amps for phase, amps in measured.items() if phase not in unread}
    book.remember(
        replace(
            started,
            phases=replace(
                started.phases,
                meter=meter,
                currents=currents,
                read_at=dict.fromkeys(currents, AT),
                watches={phase: _watch(phase in overloaded, phase in calming) for phase in MEASURED_PHASES},
                last_currents={} if last_l2 is None else {LoadPhase.L2: Decimal(last_l2)},
                last_read_at={} if last_l2 is None else {LoadPhase.L2: AT - 90},
                estimated=estimate.phase_at(NOW),
            ),
            readings={} if readings is None else readings,
            shedding=ShedState() if shedding is None else shedding,
        ),
    )


def _unread(meter: MeterWatch) -> frozenset[LoadPhase]:
    return frozenset() if meter.stale_since is None else frozenset(MEASURED_PHASES)


def _watch(overloaded: bool, calming: bool) -> PhaseWatch:
    overload = OverloadWatch(overloaded=overloaded, calm_since=AT - 10 if calming else None)
    return PhaseWatch(live=overload, dry_run=overload)


def _would_wait(phase: LoadPhase, amps: str | None, reason: StartRefusal) -> StartWouldWaitDryRun:
    return StartWouldWaitDryRun(
        load='kitchen',
        name='Кухня',
        phase=phase,
        amps=None if amps is None else Decimal(amps),
        load_amps=Decimal('8.0'),
        reason=reason,
        occurred_at=NOW,
    )


@pytest.fixture
def f_book() -> GuardBook:
    return GuardBook()


@pytest.fixture
def f_gate(f_book: GuardBook) -> GuardLoadGate:
    return GuardLoadGate(book=f_book, clock=MonotonicClockStub(now=AT))


@pytest.fixture
def f_live_gate(request: pytest.FixtureRequest, f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    _remember(f_book, management_live=True, l2=request.param)
    return f_gate


@pytest.fixture
def f_gate_before_the_source_is_live(f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    _remember(f_book, management_live=True, live_sources=frozenset())
    return f_gate


@pytest.fixture
def f_gate_seconds_after_live_starts(f_book: GuardBook) -> GuardLoadGate:
    _remember(f_book, management_live=True)
    clock = MonotonicClockStub(now=AT)
    gate = GuardLoadGate(book=f_book, clock=clock)
    gate.ask_starts([KITCHEN_START], NOW)
    clock.advance(30)
    gate.ask_source_starts([CONVECTOR_START], NOW)
    clock.advance(5)
    return gate


@pytest.fixture
def f_dry_run_gate(f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    _remember(f_book, management_live=False, l2='13.0')
    return f_gate


@pytest.fixture
def f_dry_run_gate_estimating(
    request: pytest.FixtureRequest,
    f_book: GuardBook,
    f_gate: GuardLoadGate,
) -> GuardLoadGate:
    _remember(f_book, management_live=False, l2='13.0', estimate=request.param)
    return f_gate


@pytest.fixture
def f_unseen_meter_gate(request: pytest.FixtureRequest, f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    _remember(f_book, management_live=request.param, meter=MeterWatch(seen=False, stale_since=AT - 10))
    return f_gate


@pytest.fixture
def f_lost_meter_gate(request: pytest.FixtureRequest, f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    readings = {'hallway': HALLWAY_HEATING} if request.param else {}
    _remember(f_book, management_live=True, meter=MeterWatch(seen=True, stale_since=AT - 60), readings=readings)
    return f_gate


@pytest.fixture
def f_partly_lost_meter_gate(request: pytest.FixtureRequest, f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    management_live, silent, overloaded = request.param
    _remember(f_book, management_live=management_live, meter=LOST, l2='13.0', silent=silent, overloaded=overloaded)
    return f_gate


@pytest.fixture
def f_silent_phase_gate(request: pytest.FixtureRequest, f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    management_live, last_l2 = request.param
    _remember(f_book, management_live=management_live, meter=LOST, silent=frozenset({LoadPhase.L2}), last_l2=last_l2)
    return f_gate


@pytest.fixture
def f_handed_back_gate(request: pytest.FixtureRequest, f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    shed = Shed(
        load='kitchen',
        phase=LoadPhase.L2,
        amps=Decimal('8.0'),
        live=True,
        reason=ShedReason.OVERLOAD,
        was_on=None,
        device='thermostat-kitchen',
        at=AT - 600,
        occurred_at=NOW,
        settled_at=AT - 595,
    )
    _remember(
        f_book,
        management_live=True,
        meter=LOST,
        silent=frozenset({LoadPhase.L2}),
        calming=request.param,
        shedding=ShedState(handed_back={'kitchen': shed}),
    )
    return f_gate


@pytest.fixture
def f_stale_meter_gate(f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    _remember(f_book, management_live=False, meter=MeterWatch(seen=True, stale_since=AT - 10))
    return f_gate


@pytest.fixture
def f_dry_run_shed_gate(f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    shed = Shed(
        load='hallway',
        phase=LoadPhase.L2,
        amps=Decimal('6.0'),
        live=False,
        reason=ShedReason.OVERLOAD,
        was_on=None,
        device='thermostat-hallway',
        at=AT - 600,
        occurred_at=NOW,
        settled_at=AT - 595,
    )
    _remember(f_book, management_live=True, l2='18.0', shedding=ShedState(sheds={'hallway': shed}))
    return f_gate


@pytest.fixture
def f_settling_shed_gate(request: pytest.FixtureRequest, f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    shed = Shed(
        load='boiler-1f',
        phase=LoadPhase.L2,
        amps=Decimal('6.0'),
        live=True,
        reason=ShedReason.OVERLOAD,
        was_on=True,
        device='plug-boiler-1f',
        at=AT - 1,
        occurred_at=NOW,
        settled_at=AT + 4,
    )
    _remember(f_book, management_live=True, l2=request.param, shedding=ShedState(sheds={'boiler-1f': shed}))
    return f_gate


@pytest.fixture
def f_shed_gate(f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    shed = Shed(
        load='kitchen',
        phase=LoadPhase.L2,
        amps=Decimal('8.0'),
        live=True,
        reason=ShedReason.OVERLOAD,
        was_on=None,
        device='thermostat-kitchen',
        at=AT - 30,
        occurred_at=NOW,
        settled_at=AT - 25,
    )
    _remember(f_book, management_live=True, shedding=ShedState(sheds={'kitchen': shed}))
    return f_gate


@pytest.fixture
def f_shed_source_gate(f_book: GuardBook, f_gate: GuardLoadGate) -> GuardLoadGate:
    shed = Shed(
        load='convector-office',
        phase=LoadPhase.L2,
        amps=Decimal('8.7'),
        live=True,
        reason=ShedReason.OVERLOAD,
        was_on=True,
        device='heater-office',
        at=AT - 30,
        occurred_at=NOW,
        settled_at=AT - 25,
    )
    _remember(f_book, management_live=True, shedding=ShedState(sheds={'convector-office': shed}))
    return f_gate


def test_gate_holds_the_zones_of_live_sheds(f_shed_gate: GuardLoadGate) -> None:
    assert (f_shed_gate.held_zones(), f_shed_gate.held_sources()) == (frozenset({'kitchen'}), frozenset())


def test_gate_holds_the_heat_sources_of_live_sheds(f_shed_source_gate: GuardLoadGate) -> None:
    assert (f_shed_source_gate.held_sources(), f_shed_source_gate.held_zones()) == (
        frozenset({'convector-office'}),
        frozenset(),
    )


@pytest.mark.parametrize('f_live_gate', ['10.0'], indirect=True)
def test_gate_names_the_heat_sources_whose_live_starts_need_a_permit(f_live_gate: GuardLoadGate) -> None:
    assert f_live_gate.gated_sources() == frozenset({'convector-office'})


def test_gate_names_no_heat_source_before_the_guard_reads_it_live(
    f_gate_before_the_source_is_live: GuardLoadGate,
) -> None:
    assert f_gate_before_the_source_is_live.gated_sources() == frozenset()


def test_gate_counts_a_floor_s_live_start_from_the_moment_its_command_went_out(
    f_gate_seconds_after_live_starts: GuardLoadGate,
    f_book: GuardBook,
) -> None:
    f_gate_seconds_after_live_starts.note_started('kitchen')

    assert f_book.live_starts(AT + 35) == {'kitchen': AT + 35, 'convector-office': math.inf}


def test_gate_counts_a_heat_source_s_live_start_from_the_moment_its_command_went_out(
    f_gate_seconds_after_live_starts: GuardLoadGate,
    f_book: GuardBook,
) -> None:
    f_gate_seconds_after_live_starts.note_source_started('convector-office')

    assert f_book.live_starts(AT + 35) == {'kitchen': math.inf, 'convector-office': AT + 35}


@pytest.mark.parametrize(
    ('f_live_gate', 'answer', 'last_permit_at'),
    [('11.0', GRANTED, AT), ('11.5', WAITS, None)],
    ids=['room_for_its_rated_current', 'no_room_for_its_rated_current'],
    indirect=['f_live_gate'],
)
def test_live_start_of_a_heat_source_takes_a_permit_or_waits_for_room(
    f_live_gate: GuardLoadGate,
    f_book: GuardBook,
    answer: StartAnswer,
    last_permit_at: float | None,
) -> None:
    answers = f_live_gate.ask_source_starts([CONVECTOR_START], NOW)

    assert (answers, f_book.last_permit_at()) == ({'convector-office': answer}, last_permit_at)


@pytest.mark.parametrize('f_lost_meter_gate', [False], indirect=True)
def test_lost_meter_starts_no_heat_source(f_lost_meter_gate: GuardLoadGate) -> None:
    assert f_lost_meter_gate.ask_source_starts([CONVECTOR_START], NOW) == {'convector-office': WAITS}


def test_source_cycle_ends_no_waiting_episode_of_the_zones(f_dry_run_gate: GuardLoadGate) -> None:
    f_dry_run_gate.ask_starts([KITCHEN_START], NOW)
    source = f_dry_run_gate.ask_source_starts([CONVECTOR_START], NOW)
    zones = f_dry_run_gate.ask_starts([KITCHEN_START], NOW)

    assert (source, zones) == (
        {
            'convector-office': StartAnswer(
                granted=True,
                note=StartWouldWaitDryRun(
                    load='convector-office',
                    name='Конвектор: кабинет',
                    phase=LoadPhase.L2,
                    amps=Decimal('21.7'),
                    load_amps=Decimal('8.7'),
                    reason=StartRefusal.NO_HEADROOM,
                    occurred_at=NOW,
                ),
            ),
        },
        {'kitchen': GRANTED},
    )


@pytest.mark.parametrize('f_live_gate', ['10.0'], indirect=True)
def test_gate_names_the_zones_whose_live_starts_need_a_permit(f_live_gate: GuardLoadGate) -> None:
    assert f_live_gate.gated_zones() == frozenset({'hallway', 'kitchen', 'living-room'})


def test_gate_names_no_zone_while_load_management_is_not_live(f_dry_run_gate: GuardLoadGate) -> None:
    assert f_dry_run_gate.gated_zones() == frozenset()


def test_gate_names_no_zone_before_the_guard_has_watched_a_second(f_gate: GuardLoadGate) -> None:
    assert f_gate.gated_zones() == frozenset()


def test_every_start_goes_before_the_guard_has_watched_a_second(f_gate: GuardLoadGate, f_book: GuardBook) -> None:
    answers = f_gate.ask_starts([KITCHEN_START], NOW)

    assert (answers, f_book.last_permit_at()) == ({}, None)


@pytest.mark.parametrize('f_live_gate', ['10.0'], indirect=True)
def test_zone_without_a_load_is_not_gated(f_live_gate: GuardLoadGate) -> None:
    assert f_live_gate.ask_starts([ZoneStart(zone='attic', writes_live=True)], NOW) == {}


@pytest.mark.parametrize(
    ('f_live_gate', 'answer', 'last_permit_at'),
    [('12.0', GRANTED, AT), ('12.5', WAITS, None)],
    ids=['room_under_the_start_ceiling', 'no_room_under_the_start_ceiling'],
    indirect=['f_live_gate'],
)
def test_live_start_takes_a_permit_or_waits_for_room(
    f_live_gate: GuardLoadGate,
    f_book: GuardBook,
    answer: StartAnswer,
    last_permit_at: float | None,
) -> None:
    answers = f_live_gate.ask_starts([KITCHEN_START], NOW)

    assert (answers, f_book.last_permit_at()) == ({'kitchen': answer}, last_permit_at)


@pytest.mark.parametrize('f_live_gate', ['10.0'], indirect=True)
def test_live_starts_of_one_cycle_are_served_most_important_first(f_live_gate: GuardLoadGate) -> None:
    answers = f_live_gate.ask_starts([KITCHEN_START, ZoneStart(zone='living-room', writes_live=True)], NOW)

    assert answers == {'kitchen': WAITS, 'living-room': GRANTED}


@pytest.mark.parametrize('f_live_gate', ['10.0'], indirect=True)
def test_start_of_a_zone_whose_writes_are_held_back_only_checks_the_gate(
    f_live_gate: GuardLoadGate,
    f_book: GuardBook,
) -> None:
    answers = f_live_gate.ask_starts([ZoneStart(zone='kitchen', writes_live=False)], NOW)

    assert (answers, f_book.last_permit_at()) == ({'kitchen': GRANTED}, None)


def test_dry_run_start_that_would_wait_is_noted_once_a_waiting_episode(f_dry_run_gate: GuardLoadGate) -> None:
    first = f_dry_run_gate.ask_starts([KITCHEN_START], NOW)
    second = f_dry_run_gate.ask_starts([KITCHEN_START], NOW)

    assert (first, second) == (
        {'kitchen': StartAnswer(granted=True, note=_would_wait(LoadPhase.L2, '21.0', StartRefusal.NO_HEADROOM))},
        {'kitchen': GRANTED},
    )


def test_dry_run_start_that_waits_again_after_its_episode_ended_is_noted_again(f_dry_run_gate: GuardLoadGate) -> None:
    f_dry_run_gate.ask_starts([KITCHEN_START], NOW)
    f_dry_run_gate.ask_starts([], NOW)

    assert f_dry_run_gate.ask_starts([KITCHEN_START], NOW) == {
        'kitchen': StartAnswer(granted=True, note=_would_wait(LoadPhase.L2, '21.0', StartRefusal.NO_HEADROOM)),
    }


@pytest.mark.parametrize(
    ('f_dry_run_gate_estimating', 'estimated'),
    [
        (ESTIMATING_L2, True),
        (replace(ESTIMATING_L2, phase=LoadPhase.L1), False),
        (replace(ESTIMATING_L2, until=NOW), False),
    ],
    ids=['on_the_estimated_phase', 'beside_the_estimated_phase', 'after_the_estimate_ended'],
    indirect=['f_dry_run_gate_estimating'],
)
def test_dry_run_start_that_would_wait_says_whether_its_phase_is_estimated(
    f_dry_run_gate_estimating: GuardLoadGate,
    estimated: bool,
) -> None:
    note = replace(_would_wait(LoadPhase.L2, '21.0', StartRefusal.NO_HEADROOM), estimated=estimated)

    assert f_dry_run_gate_estimating.ask_starts([KITCHEN_START], NOW) == {
        'kitchen': StartAnswer(granted=True, note=note),
    }


def test_dry_run_start_notes_a_meter_stale_since_its_last_reading(f_stale_meter_gate: GuardLoadGate) -> None:
    assert f_stale_meter_gate.ask_starts([KITCHEN_START], NOW) == {
        'kitchen': StartAnswer(granted=True, note=_would_wait(LoadPhase.L2, None, StartRefusal.METER_STALE)),
    }


@pytest.mark.parametrize(
    ('f_unseen_meter_gate', 'answers'),
    [(False, {}), (True, {'kitchen': WAITS})],
    ids=['dry_run_stays_quiet', 'live_waits'],
    indirect=['f_unseen_meter_gate'],
)
def test_meter_that_never_reported_stops_live_starts_and_keeps_dry_run_quiet(
    f_unseen_meter_gate: GuardLoadGate,
    answers: dict[str, StartAnswer],
) -> None:
    assert f_unseen_meter_gate.ask_starts([KITCHEN_START], NOW) == answers


@pytest.mark.parametrize(
    ('f_lost_meter_gate', 'answer'),
    [(False, GRANTED), (True, WAITS)],
    ids=['no_other_floor_draws_on_its_phase', 'another_floor_draws_on_its_phase'],
    indirect=['f_lost_meter_gate'],
)
def test_lost_meter_starts_a_floor_within_one_drawing_floor_a_phase(
    f_lost_meter_gate: GuardLoadGate,
    answer: StartAnswer,
) -> None:
    assert f_lost_meter_gate.ask_starts([KITCHEN_START], NOW) == {'kitchen': answer}


@pytest.mark.parametrize(
    ('f_partly_lost_meter_gate', 'answer'),
    [
        ((True, frozenset({LoadPhase.L2}), frozenset({LoadPhase.L2})), WAITS),
        ((True, frozenset({LoadPhase.L2}), frozenset({LoadPhase.L1})), GRANTED),
        ((True, frozenset({LoadPhase.L3}), frozenset()), WAITS),
        (
            (False, frozenset({LoadPhase.L2}), frozenset({LoadPhase.L2})),
            StartAnswer(granted=True, note=_would_wait(LoadPhase.L2, None, StartRefusal.PHASE_OVERLOADED)),
        ),
        (
            (False, frozenset({LoadPhase.L3}), frozenset()),
            StartAnswer(granted=True, note=_would_wait(LoadPhase.L2, '21.0', StartRefusal.NO_HEADROOM)),
        ),
    ],
    ids=[
        'live_on_a_phase_that_went_silent_overloaded',
        'live_on_a_phase_that_went_silent_while_another_is_overloaded',
        'live_on_a_phase_that_reports_without_room',
        'dry_run_on_a_phase_that_went_silent_overloaded',
        'dry_run_on_a_phase_that_reports_without_room',
    ],
    indirect=['f_partly_lost_meter_gate'],
)
def test_lost_meter_starts_a_floor_only_where_its_phase_allows_it(
    f_partly_lost_meter_gate: GuardLoadGate,
    answer: StartAnswer,
) -> None:
    assert f_partly_lost_meter_gate.ask_starts([KITCHEN_START], NOW) == {'kitchen': answer}


@pytest.mark.parametrize(
    ('f_silent_phase_gate', 'answer'),
    [
        ((True, '16.0'), GRANTED),
        ((True, '16.5'), WAITS),
        (
            (False, '16.5'),
            StartAnswer(granted=True, note=_would_wait(LoadPhase.L2, '24.5', StartRefusal.PHASE_WOULD_OVERLOAD)),
        ),
    ],
    ids=[
        'live_with_room_under_the_shed_threshold',
        'live_past_the_shed_threshold',
        'dry_run_past_the_shed_threshold',
    ],
    indirect=['f_silent_phase_gate'],
)
def test_lost_meter_starts_a_floor_on_a_silent_phase_only_if_its_last_reading_keeps_it_at_the_shed_threshold(
    f_silent_phase_gate: GuardLoadGate,
    answer: StartAnswer,
) -> None:
    assert f_silent_phase_gate.ask_starts([KITCHEN_START], NOW) == {'kitchen': answer}


@pytest.mark.parametrize(
    ('f_handed_back_gate', 'answer'),
    [(frozenset({LoadPhase.L2}), GRANTED), (frozenset(), WAITS)],
    ids=['its_phase_went_silent_calm', 'its_phase_went_silent_above_the_restore_threshold'],
    indirect=['f_handed_back_gate'],
)
def test_lost_meter_starts_a_floor_handed_back_from_an_overload_only_if_the_phase_went_silent_calm(
    f_handed_back_gate: GuardLoadGate,
    answer: StartAnswer,
) -> None:
    assert f_handed_back_gate.ask_starts([KITCHEN_START], NOW) == {'kitchen': answer}


def test_dry_run_shed_makes_no_room_for_a_live_start(f_dry_run_shed_gate: GuardLoadGate, f_book: GuardBook) -> None:
    answers = f_dry_run_shed_gate.ask_starts([KITCHEN_START], NOW)

    assert (answers, f_book.last_permit_at()) == ({'kitchen': WAITS}, None)


def test_dry_run_start_counts_the_room_a_dry_run_shed_would_make(
    f_dry_run_shed_gate: GuardLoadGate,
    f_book: GuardBook,
) -> None:
    answers = f_dry_run_shed_gate.ask_starts([ZoneStart(zone='kitchen', writes_live=False)], NOW)

    assert (answers, f_book.last_permit_at()) == ({'kitchen': GRANTED}, None)


@pytest.mark.parametrize(
    ('f_settling_shed_gate', 'answer', 'last_permit_at'),
    [('18.0', WAITS, None), ('12.0', GRANTED, AT)],
    ids=['meter_already_shows_the_drop', 'room_measured_with_the_drop'],
    indirect=['f_settling_shed_gate'],
)
def test_live_start_counts_a_settling_shed_only_by_the_drop_the_meter_measures(
    f_settling_shed_gate: GuardLoadGate,
    f_book: GuardBook,
    answer: StartAnswer,
    last_permit_at: float | None,
) -> None:
    answers = f_settling_shed_gate.ask_starts([KITCHEN_START], NOW)

    assert (answers, f_book.last_permit_at()) == ({'kitchen': answer}, last_permit_at)
