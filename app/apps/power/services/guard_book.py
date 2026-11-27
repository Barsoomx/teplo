import threading
from collections.abc import Mapping, Sequence

from apps.power.domain.control import PhaseThresholds
from apps.power.domain.estimate import EstimateMean, EstimateTally, PhaseEstimate
from apps.power.domain.guard import GuardState
from apps.power.domain.live_start import LiveStart
from apps.power.domain.load_status import LoadStatus
from apps.power.domain.loads import LoadPhase
from apps.power.domain.meter_watch import MeterCondition
from apps.power.domain.start_gate import StartDecision, StartRequest, decide_starts
from apps.power.domain.view import GuardView


class GuardBook:
    def __init__(self) -> None:
        self._state: GuardState | None = None
        self._last_permit_at: float | None = None
        self._live_starts: dict[str, LiveStart] = {}
        self._waiting: frozenset[str] = frozenset()
        self._estimates: dict[LoadPhase, EstimateTally] = {}
        self._lock = threading.Lock()

    def state(self) -> GuardState | None:
        with self._lock:
            return self._state

    def remember(self, state: GuardState) -> None:
        with self._lock:
            self._state = state

    def note_estimate(self, estimate: PhaseEstimate) -> None:
        with self._lock:
            self._estimates[estimate.phase] = self._estimates.get(estimate.phase, EstimateTally()).added(estimate.amps)

    def capture_estimates(self) -> tuple[EstimateMean, ...]:
        with self._lock:
            estimates = self._estimates
            self._estimates = {}
        return tuple(tally.mean(phase) for phase, tally in estimates.items() if tally.seconds > 0)

    def held_zones(self) -> frozenset[str]:
        with self._lock:
            return frozenset() if self._state is None else self._state.held_zones

    def held_sources(self) -> frozenset[str]:
        with self._lock:
            return frozenset() if self._state is None else self._state.held_sources

    def last_permit_at(self) -> float | None:
        with self._lock:
            return self._last_permit_at

    def permit_start(
        self,
        load: LoadStatus,
        *,
        meter: MeterCondition,
        view: GuardView,
        at: float,
        thresholds: PhaseThresholds,
    ) -> StartDecision:
        decisions = self.serve_starts(
            (StartRequest(load=load, live=True),),
            meter=meter,
            live_view=view,
            dry_run_view=view,
            at=at,
            thresholds=thresholds,
        )
        return decisions[load.slug]

    def serve_starts(
        self,
        requests: Sequence[StartRequest],
        *,
        meter: MeterCondition,
        live_view: GuardView,
        dry_run_view: GuardView,
        at: float,
        thresholds: PhaseThresholds,
    ) -> Mapping[str, StartDecision]:
        with self._lock:
            served = decide_starts(
                requests,
                meter=meter,
                live_view=live_view,
                dry_run_view=dry_run_view,
                last_permit_at=self._last_permit_at,
                at=at,
                thresholds=thresholds,
            )
            self._last_permit_at = served.last_permit_at
            self._live_starts.update(
                (request.load.slug, LiveStart(permitted_at=at, sent_at=None))
                for request in requests
                if request.live and served.decisions[request.load.slug].granted
            )
            return served.decisions

    def live_starts(self, at: float) -> Mapping[str, float]:
        with self._lock:
            starts = dict(self._live_starts)
        counted = {load: start.counted_until_read_after(at) for load, start in starts.items()}
        return {load: until for load, until in counted.items() if until is not None}

    def note_started(self, load: str, at: float) -> None:
        with self._lock:
            start = self._live_starts.get(load)
            if start is not None:
                self._live_starts[load] = start.sent_by(at)

    def note_switched_on(self, load: str, at: float) -> None:
        with self._lock:
            self._live_starts[load] = LiveStart.sent(at)

    def waiting(self) -> frozenset[str]:
        with self._lock:
            return self._waiting

    def note_waiting(self, scope: frozenset[str], waiting: frozenset[str]) -> frozenset[str]:
        with self._lock:
            began = waiting - self._waiting
            self._waiting = (self._waiting - scope) | waiting
            return began


guard_book = GuardBook()
