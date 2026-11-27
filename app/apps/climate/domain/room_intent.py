from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum

from apps.climate.domain.heat_sources import FireplaceRecord
from apps.climate.domain.modes import ScheduleMode
from apps.climate.domain.optimal_start import NO_LEAD
from apps.climate.domain.peak_hold import PeakHold
from apps.climate.domain.room_climate import RoomClimateSettings
from apps.climate.domain.schedule import next_comfort_start, next_transition, resolve_mode
from apps.climate.domain.zone import AirTargets, ZoneSettings
from apps.climate.domain.zone_config import tenths
from apps.climate.domain.zone_intent import ForcedTarget, ZoneIntent
from apps.core.domain.settings import SettingProblem
from apps.presence.domain.occupancy import KNOWN_OCCUPANCY, Occupancy

OVERRIDE_DURATION = timedelta(hours=2)
OVERRIDE_STEP = Decimal('0.5')
COMMAND_STEP = Decimal('1.0')
OVERRIDE_TARGET_MIN = Decimal('10.0')
OVERRIDE_TARGET_MAX = Decimal('30.0')
MAX_GUEST_NIGHTS = 3
GUESTS_HORIZON = timedelta(days=MAX_GUEST_NIGHTS + 1)
GUESTS_NIGHT_ENDS_HOUR = 6
DAY = timedelta(days=1)


class IntentReason(StrEnum):
    OVERRIDE = 'override'
    CLOCK = 'clock'
    GUESTS = 'guests'
    COMFORT = 'comfort'
    SETBACK = 'setback'
    OCCUPIED = 'occupied'
    VACANT = 'vacant'


OCCUPANCY_REASONS = frozenset({IntentReason.OCCUPIED, IntentReason.VACANT})


class OverrideChange(StrEnum):
    UP = 'up'
    DOWN = 'down'
    WARMER = 'warmer'
    COOLER = 'cooler'
    SET = 'set'


@dataclass(frozen=True, kw_only=True)
class RoomIntent:
    room: str
    reason: IntentReason
    target: Decimal
    until: datetime | None
    forced: tuple[ForcedTarget, ...]

    @property
    def raised_by_override(self) -> bool:
        if self.reason is not IntentReason.OVERRIDE or not self.forced:
            return False

        override = self.forced[-1]
        return override.target > override.beneath


@dataclass(frozen=True, kw_only=True)
class GuestsRecord:
    until: datetime | None
    end_hour: int


@dataclass(frozen=True, kw_only=True)
class RoomIntents:
    rooms: tuple[RoomClimateSettings, ...]
    by_room: Mapping[str, RoomIntent]
    now: datetime
    fireplaces: tuple[FireplaceRecord, ...] = ()
    manual_hold_live: bool = False
    occupancy: Mapping[str, Occupancy] = field(default_factory=dict)
    would_be: Mapping[str, RoomIntent] = field(default_factory=dict)
    peak: PeakHold | None = None

    def of(self, room: str) -> RoomIntent | None:
        return self.by_room.get(room)

    def occupancy_of(self, room: str) -> Occupancy | None:
        return self.occupancy.get(room)

    def would_be_of(self, room: str) -> RoomIntent | None:
        return self.would_be.get(room)

    def fireplace(self, room: str) -> FireplaceRecord | None:
        return next((fireplace for fireplace in self.fireplaces if fireplace.room_slug == room), None)

    def lit_rooms(self) -> frozenset[str]:
        return frozenset(fireplace.room_slug for fireplace in self.fireplaces if fireplace.lit(self.now))

    def zone_intent(
        self,
        zone: ZoneSettings,
        *,
        backed_up: frozenset[str],
        heated: frozenset[str] = frozenset(),
    ) -> ZoneIntent:
        intent = None if zone.room_slug is None else self.of(zone.room_slug)
        forced = () if intent is None else intent.forced
        hands_off = self.manual_hold_live and zone.held_by_hand(self.now)
        peak = self._peak_of(zone, intent)
        return ZoneIntent(
            forced=forced,
            backup=zone.slug in backed_up,
            learns=not forced and not hands_off and zone.room_slug not in heated and not _held(peak),
            hands_off=hands_off,
            peak=peak,
        )

    def _peak_of(self, zone: ZoneSettings, intent: RoomIntent | None) -> PeakHold | None:
        if self.peak is None or zone.peak_exempt or zone.is_boosted(self.now):
            return None

        return None if intent is not None and intent.raised_by_override else self.peak


def _held(peak: PeakHold | None) -> bool:
    return peak is not None and peak.live


def occupancy_holds(
    room: RoomClimateSettings,
    occupancy: Occupancy,
    *,
    guests_until: datetime | None,
    now: datetime,
) -> bool:
    if not room.follows_occupancy or room.has_floor or occupancy not in KNOWN_OCCUPANCY:
        return False

    return not (room.guest_room and guests_active(guests_until, now))


def resolve_room_intent(
    room: RoomClimateSettings,
    *,
    now: datetime,
    clock_trusted: bool,
    guests_until: datetime | None,
    occupancy: Occupancy = Occupancy.UNKNOWN,
) -> RoomIntent:
    floors = _beneath_override(room, now=now, clock_trusted=clock_trusted, guests_until=guests_until)
    beneath = (
        _by_occupancy(room, occupancy, floors)
        if occupancy_holds(room, occupancy, guests_until=guests_until, now=now)
        else floors
    )
    override = room.override
    if override is None or not now < override.until <= now + OVERRIDE_DURATION:
        return beneath

    return RoomIntent(
        room=room.slug,
        reason=IntentReason.OVERRIDE,
        target=override.target,
        until=override.until,
        forced=(*floors.forced, ForcedTarget(target=override.target, beneath=floors.target)),
    )


def resolve_room_intents(
    rooms: Iterable[RoomClimateSettings],
    *,
    now: datetime,
    clock_trusted: bool,
    guests_until: datetime | None,
    fireplaces: Iterable[FireplaceRecord] = (),
    manual_hold_live: bool = False,
    occupancy: Mapping[str, Occupancy] | None = None,
    peak: PeakHold | None = None,
) -> RoomIntents:
    settled = tuple(rooms)
    known: Mapping[str, Occupancy] = {} if occupancy is None else occupancy
    by_room: dict[str, RoomIntent] = {}
    would_be: dict[str, RoomIntent] = {}
    for room in settled:
        state = known.get(room.slug, Occupancy.UNKNOWN)
        by_room[room.slug] = resolve_room_intent(
            room,
            now=now,
            clock_trusted=clock_trusted,
            guests_until=guests_until,
            occupancy=state,
        )
        if room.follows_occupancy or state not in KNOWN_OCCUPANCY:
            continue

        intent = resolve_room_intent(
            replace(room, follows_occupancy=True),
            now=now,
            clock_trusted=clock_trusted,
            guests_until=guests_until,
            occupancy=state,
        )
        if intent.reason in OCCUPANCY_REASONS:
            would_be[room.slug] = intent
    return RoomIntents(
        rooms=settled,
        by_room=by_room,
        now=now,
        fireplaces=tuple(fireplaces),
        manual_hold_live=manual_hold_live,
        occupancy=known,
        would_be=would_be,
        peak=peak,
    )


def guests_active(until: datetime | None, now: datetime) -> bool:
    return until is not None and now < until <= now + GUESTS_HORIZON


def override_target(
    intent: RoomIntent,
    targets: AirTargets,
    change: OverrideChange,
    value: Decimal | None,
) -> Decimal:
    base = intent.target
    targets_by_change = {
        OverrideChange.UP: base + OVERRIDE_STEP,
        OverrideChange.DOWN: base - OVERRIDE_STEP,
        OverrideChange.WARMER: max(base + COMMAND_STEP, targets.comfort),
        OverrideChange.COOLER: base - COMMAND_STEP,
        OverrideChange.SET: base if value is None else value,
    }
    return tenths(targets_by_change[change])


def override_problems(target: Decimal) -> tuple[SettingProblem, ...]:
    if OVERRIDE_TARGET_MIN <= target <= OVERRIDE_TARGET_MAX:
        return ()

    return (SettingProblem(field='target', code='out_of_range'),)


def guests_end(now: datetime, nights: int, end_hour: int) -> datetime:
    first_day = now.date() if now.hour < GUESTS_NIGHT_ENDS_HOUR else now.date() + DAY
    first = datetime.combine(first_day, time(end_hour), tzinfo=now.tzinfo)
    checkout = first if first > now else first + DAY
    return checkout + (nights - 1) * DAY


def _beneath_override(
    room: RoomClimateSettings,
    *,
    now: datetime,
    clock_trusted: bool,
    guests_until: datetime | None,
) -> RoomIntent:
    if not clock_trusted:
        return RoomIntent(
            room=room.slug,
            reason=IntentReason.CLOCK,
            target=room.targets.comfort,
            until=None,
            forced=(),
        )

    scheduled = _scheduled(room, now)
    if not room.guest_room or not guests_active(guests_until, now):
        return scheduled

    return RoomIntent(
        room=room.slug,
        reason=IntentReason.GUESTS,
        target=room.targets.comfort,
        until=guests_until,
        forced=(ForcedTarget(target=room.targets.comfort, beneath=scheduled.target),),
    )


def _by_occupancy(room: RoomClimateSettings, occupancy: Occupancy, floors: RoomIntent) -> RoomIntent:
    occupied = occupancy is Occupancy.OCCUPIED
    return RoomIntent(
        room=room.slug,
        reason=IntentReason.OCCUPIED if occupied else IntentReason.VACANT,
        target=room.targets.comfort if occupied else room.targets.night,
        until=None,
        forced=floors.forced,
    )


def _scheduled(room: RoomClimateSettings, now: datetime) -> RoomIntent:
    if resolve_mode(room.windows, now, NO_LEAD) is ScheduleMode.COMFORT:
        transition = next_transition(room.windows, now, NO_LEAD)
        return RoomIntent(
            room=room.slug,
            reason=IntentReason.COMFORT,
            target=room.targets.comfort,
            until=None if transition is None else transition.at,
            forced=(),
        )

    return RoomIntent(
        room=room.slug,
        reason=IntentReason.SETBACK,
        target=room.targets.night,
        until=next_comfort_start(room.windows, now),
        forced=(),
    )
