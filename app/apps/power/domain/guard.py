from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal

from apps.power.domain.control import LoadControl
from apps.power.domain.estimate import PhaseEstimate
from apps.power.domain.ev_detection import EvWatch, OpenEvCharge
from apps.power.domain.load_status import LoadReading, LoadStatus
from apps.power.domain.loads import MEASURED_PHASES, LearnedPhase, LiveShed, LoadPhase, LoadRecord
from apps.power.domain.meter_watch import MeterWatch
from apps.power.domain.phase_learning import LearningState
from apps.power.domain.phase_samples import SAMPLE_SPAN, PhaseSample
from apps.power.domain.phase_watch import PhaseAmps, PhaseWatch, calming_phases, overloaded_phases
from apps.power.domain.shedding import Shed, UnconfirmedShed, in_view, relief
from apps.power.domain.view import GuardView


@dataclass(frozen=True, kw_only=True)
class GuardLoads:
    records: tuple[LoadRecord, ...]
    control: LoadControl
    live_zones: frozenset[str]
    meter: str | None
    read_at: float
    live_sources: frozenset[str] = frozenset()

    def record(self, slug: str) -> LoadRecord | None:
        return next((record for record in self.records if record.slug == slug), None)

    def with_learned(self, slug: str, learned: LearnedPhase) -> 'GuardLoads':
        return replace(
            self,
            records=tuple(
                replace(record, learned=learned) if record.slug == slug else record for record in self.records
            ),
        )


@dataclass(frozen=True, kw_only=True)
class SeenReading:
    polled_at: datetime
    reading: LoadReading


@dataclass(frozen=True, kw_only=True)
class PhaseState:
    meter: MeterWatch
    currents: Mapping[LoadPhase, Decimal]
    read_at: Mapping[LoadPhase, float]
    watches: Mapping[LoadPhase, PhaseWatch]
    samples: tuple[PhaseSample, ...]
    last_currents: Mapping[LoadPhase, Decimal] = field(default_factory=dict)
    last_read_at: Mapping[LoadPhase, float] = field(default_factory=dict)
    estimate: PhaseEstimate | None = None
    estimated: LoadPhase | None = None

    @property
    def silent_currents(self) -> dict[LoadPhase, Decimal]:
        return {phase: amps for phase, amps in self.last_currents.items() if phase not in self.currents}

    @classmethod
    def started(cls, at: float) -> 'PhaseState':
        return cls(
            meter=MeterWatch.started(at),
            currents={},
            read_at={},
            watches={phase: PhaseWatch() for phase in MEASURED_PHASES},
            samples=(),
        )


@dataclass(frozen=True, kw_only=True)
class TrackTimes:
    last_restore_at: float | None = None
    last_limp_shed_at: float | None = None


@dataclass(frozen=True, kw_only=True)
class ShedState:
    sheds: Mapping[str, Shed] = field(default_factory=dict)
    resumed: bool = False
    live: TrackTimes = TrackTimes()
    dry_run: TrackTimes = TrackTimes()
    failed: Mapping[str, float] = field(default_factory=dict)
    unconfirmed: Mapping[str, UnconfirmedShed] = field(default_factory=dict)
    overridden: Mapping[str, LoadPhase] = field(default_factory=dict)
    handed_back: Mapping[str, Shed] = field(default_factory=dict)
    unsaved: Mapping[str, LiveShed | None] = field(default_factory=dict)
    save_failed_at: float | None = None

    def times(self, *, live: bool) -> TrackTimes:
        return self.live if live else self.dry_run

    def with_times(self, times: TrackTimes, *, live: bool) -> 'ShedState':
        return replace(self, live=times) if live else replace(self, dry_run=times)


@dataclass(frozen=True, kw_only=True)
class GuardState:
    loads: GuardLoads
    phases: PhaseState
    readings: Mapping[str, SeenReading]
    learning: LearningState
    ev: tuple[EvWatch, ...]
    shedding: ShedState
    ev_pending: tuple[OpenEvCharge, ...] = ()

    @classmethod
    def started(cls, loads: GuardLoads, at: float, ev_pending: tuple[OpenEvCharge, ...] = ()) -> 'GuardState':
        return cls(
            loads=loads,
            phases=PhaseState.started(at),
            readings={},
            learning=LearningState(),
            ev=(),
            shedding=ShedState(),
            ev_pending=ev_pending,
        )

    @property
    def held_zones(self) -> frozenset[str]:
        live = self._live_sheds
        return frozenset(
            record.zone_slug for record in self.loads.records if record.zone_slug is not None and record.slug in live
        )

    @property
    def held_sources(self) -> frozenset[str]:
        live = self._live_sheds
        return frozenset(
            record.source_slug
            for record in self.loads.records
            if record.source_slug is not None and record.slug in live
        )

    @property
    def _live_sheds(self) -> frozenset[str]:
        return frozenset(slug for slug, shed in self.shedding.sheds.items() if shed.live)


def follow_samples(
    samples: tuple[PhaseSample, ...],
    currents: Mapping[LoadPhase, Decimal],
    at: float,
) -> tuple[PhaseSample, ...]:
    kept_since = at - SAMPLE_SPAN.total_seconds()
    kept = tuple(sample for sample in samples if sample.at >= kept_since)
    if any(phase not in currents for phase in MEASURED_PHASES):
        return kept

    return (*kept, PhaseSample(at=at, amps=dict(currents)))


def load_statuses(
    loads: GuardLoads,
    readings: Mapping[str, SeenReading],
    shedding: ShedState,
    *,
    live: bool,
) -> tuple[LoadStatus, ...]:
    return tuple(
        LoadStatus.of(
            record,
            usable_reading(readings.get(record.slug), shedding.failed.get(record.slug)),
            shed=_shed_in_view(shedding.sheds.get(record.slug), live=live),
            default_amps=loads.control.default_amps,
        )
        for record in loads.records
    )


def relieved_currents(
    currents: Mapping[LoadPhase, Decimal],
    read_at: Mapping[LoadPhase, float],
    sheds: Iterable[Shed],
    *,
    estimated: LoadPhase | None = None,
) -> dict[LoadPhase, Decimal]:
    kept = tuple(sheds)
    return {
        phase: current - relief(kept, phase, read_at[phase], estimated=phase is estimated)
        for phase, current in currents.items()
    }


def phase_amps(
    currents: Mapping[LoadPhase, Decimal],
    measured: Mapping[LoadPhase, Decimal],
    read_at: Mapping[LoadPhase, float],
    sheds: Iterable[Shed],
    *,
    estimated: LoadPhase | None,
) -> dict[LoadPhase, PhaseAmps]:
    kept = tuple(sheds)
    live_sheds = (shed for shed in kept if in_view(shed, live=True))
    live = relieved_currents(currents, read_at, live_sheds, estimated=estimated)
    dry_run = relieved_currents(currents, read_at, kept, estimated=estimated)
    return {
        phase: PhaseAmps(measured=measured[phase], live=live[phase], dry_run=dry_run[phase], read_at=read_at[phase])
        for phase in currents
    }


def guard_view(state: GuardState, shedding: ShedState, *, live: bool) -> GuardView:
    return GuardView(
        currents=relieved_currents(
            state.phases.currents,
            state.phases.read_at,
            (shed for shed in shedding.sheds.values() if in_view(shed, live=live)),
            estimated=state.phases.estimated,
        ),
        loads=load_statuses(state.loads, state.readings, shedding, live=live),
        overloaded=overloaded_phases(state.phases.watches, live=live),
        calming=calming_phases(state.phases.watches, live=live),
    )


def start_view(state: GuardState, shedding: ShedState, *, live: bool) -> GuardView:
    dry_run_sheds = tuple(shed for shed in shedding.sheds.values() if not shed.live and not live)
    estimated = state.phases.estimated
    return GuardView(
        currents=relieved_currents(state.phases.currents, state.phases.read_at, dry_run_sheds, estimated=estimated),
        loads=load_statuses(state.loads, state.readings, shedding, live=live),
        overloaded=overloaded_phases(state.phases.watches, live=live),
        calming=calming_phases(state.phases.watches, live=live),
        silent_currents=relieved_currents(
            state.phases.silent_currents,
            state.phases.last_read_at,
            dry_run_sheds,
            estimated=estimated,
        ),
    )


def awaits_reading(state: GuardState, shedding: ShedState, slug: str) -> bool:
    return slug in shedding.failed and usable_reading(state.readings.get(slug), shedding.failed[slug]) is None


def usable_reading(seen: SeenReading | None, failed_at: float | None) -> LoadReading | None:
    if seen is None or (failed_at is not None and seen.reading.read_at <= failed_at):
        return None

    return seen.reading


def _shed_in_view(shed: Shed | None, *, live: bool) -> bool:
    return shed is not None and in_view(shed, live=live)
