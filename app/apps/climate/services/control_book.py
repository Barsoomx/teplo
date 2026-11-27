import threading
import time
from collections.abc import Callable
from datetime import timedelta

from apps.climate.domain.external_heat import FireWatch
from apps.climate.domain.fast_source import SourceTarget
from apps.climate.domain.memory import ZoneMemory
from apps.climate.domain.peak_hold import PeakHold


class ControlBook:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._zones: dict[str, ZoneMemory] = {}
        self._backups: dict[str, bool] = {}
        self._fires: dict[str, FireWatch] = {}
        self._journaled_sources: dict[str, SourceTarget] = {}
        self._occupancy_journaled: dict[str, SourceTarget] = {}
        self._lockouts: dict[str, bool] = {}
        self._rooms_without_climate: set[str] = set()
        self._air_lost_at: dict[str, float] = {}
        self._peak: PeakHold | None = None
        self._lock = threading.Lock()

    def zone(self, slug: str) -> ZoneMemory:
        with self._lock:
            return self._zones.get(slug, ZoneMemory())

    def remember_zone(self, slug: str, memory: ZoneMemory) -> None:
        with self._lock:
            self._zones[slug] = memory

    def peak(self) -> PeakHold | None:
        with self._lock:
            return self._peak

    def remember_peak(self, peak: PeakHold | None) -> None:
        with self._lock:
            self._peak = peak

    def backup_active(self, room: str) -> bool:
        with self._lock:
            return self._backups.get(room, False)

    def remember_backup(self, room: str, active: bool) -> None:
        with self._lock:
            self._backups[room] = active

    def fire(self, room: str) -> FireWatch:
        with self._lock:
            return self._fires.get(room, FireWatch())

    def remember_fire(self, room: str, watch: FireWatch) -> None:
        with self._lock:
            self._fires[room] = watch

    def burning_rooms(self) -> frozenset[str]:
        with self._lock:
            return frozenset(room for room, watch in self._fires.items() if watch.burning)

    def source_journaled(self, source: str) -> SourceTarget | None:
        with self._lock:
            return self._journaled_sources.get(source)

    def remember_source_journaled(self, source: str, target: SourceTarget) -> None:
        with self._lock:
            self._journaled_sources[source] = target

    def occupancy_journaled(self, source: str) -> SourceTarget | None:
        with self._lock:
            return self._occupancy_journaled.get(source)

    def remember_occupancy_journaled(self, source: str, target: SourceTarget) -> None:
        with self._lock:
            self._occupancy_journaled[source] = target

    def forget_occupancy_journaled(self, source: str) -> None:
        with self._lock:
            self._occupancy_journaled.pop(source, None)

    def source_locked_out(self, source: str) -> bool:
        with self._lock:
            return self._lockouts.get(source, False)

    def remember_lockout(self, source: str, locked: bool) -> None:
        with self._lock:
            self._lockouts[source] = locked

    def air_lost_for(self, sensor: str, *, lost: bool) -> timedelta | None:
        with self._lock:
            if not lost:
                self._air_lost_at.pop(sensor, None)
                return None

            lost_at = self._air_lost_at.setdefault(sensor, self._clock())
            return timedelta(seconds=self._clock() - lost_at)

    def first_notice_without_climate(self, room: str) -> bool:
        with self._lock:
            noticed = room not in self._rooms_without_climate
            self._rooms_without_climate.add(room)
            return noticed


control_book = ControlBook()
