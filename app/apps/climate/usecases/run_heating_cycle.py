from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from functools import partial

import structlog
from django.conf import settings
from django.db import OperationalError
from django.utils import timezone

from apps.climate.domain.backup_heat import decide_backup_heat
from apps.climate.domain.change import ThermostatChange
from apps.climate.domain.control import ClimateControl
from apps.climate.domain.drive import StartPermits, ZoneDrive, ZoneStart, plan_drive
from apps.climate.domain.errors import ZoneNotFoundError
from apps.climate.domain.events import (
    BackupHeatDryRun,
    ExternalHeatEnded,
    ExternalHeatStarted,
    PeakFloorHoldEnded,
    PeakFloorHoldStarted,
    ZoneCommandFailed,
    ZoneCommandIssued,
    ZoneMorningRejected,
)
from apps.climate.domain.external_heat import FireStep, follow_fire
from apps.climate.domain.heat_sources import FireplaceRecord
from apps.climate.domain.learning import (
    Morning,
    ZoneLearningRecord,
    estimate_morning,
    learn_early_stop_offset,
    learn_morning,
)
from apps.climate.domain.memory import ZoneMemory, fenced
from apps.climate.domain.modes import COMMAND_SENT, ZoneCycleOutcome
from apps.climate.domain.morning_cap import morning_rate_cap
from apps.climate.domain.observation import StopWatch
from apps.climate.domain.peak_hold import PeakHold
from apps.climate.domain.ports import LoadGate, WriteGate, ZoneLearningStore, ZoneStore
from apps.climate.domain.room_climate import RoomClimateSettings
from apps.climate.domain.room_intent import RoomIntents
from apps.climate.domain.zone import ZoneSettings
from apps.climate.domain.zone_cycle import (
    MINUTE,
    CycleConditions,
    ZoneConditions,
    ZoneDecision,
    ZoneFollowUp,
    decide_zone,
    follow_zone,
    hold_air_dry_run,
)
from apps.climate.domain.zone_intent import ZoneIntent
from apps.climate.repositories.climate_settings import ClimateSettingsRepository
from apps.climate.repositories.zone import ZoneRepository
from apps.climate.repositories.zone_learning import ZoneLearningRepository
from apps.climate.services.control_book import ControlBook, control_book
from apps.climate.services.room_intents import RoomIntentReader
from apps.climate.services.write_gate import zone_write_gate
from apps.core.domain.errors import DomainError
from apps.core.domain.events import EventDispatcher, event_dispatcher
from apps.core.domain.ports import Transaction
from apps.core.domain.usecases.base import BaseUseCase
from apps.core.services.database_transaction import DatabaseTransaction
from apps.devices.domain.capabilities import FloorThermostat, ThermostatProvider
from apps.devices.services.driver_registry import driver_registry
from apps.devices.services.state_store import (
    TemperatureStateStore,
    ThermostatStateStore,
    temperature_state_store,
    thermostat_state_store,
)
from apps.power.services.guard_load_gate import GuardLoadGate

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, kw_only=True)
class RunHeatingCycleInputDTO:
    now: datetime
    monotonic: float
    clock_trusted: bool


@dataclass(frozen=True, kw_only=True)
class RunHeatingCycleOutputDTO:
    outcomes: dict[str, ZoneCycleOutcome]


@dataclass(frozen=True, kw_only=True)
class ZoneRun:
    zone: ZoneSettings
    memory: ZoneMemory
    conditions: ZoneConditions
    decision: ZoneDecision
    drive: ZoneDrive


class RunHeatingCycleUseCase(BaseUseCase[RunHeatingCycleInputDTO, RunHeatingCycleOutputDTO]):
    def __init__(
        self,
        zones: ZoneStore,
        intents: RoomIntentReader,
        climate_settings: ClimateSettingsRepository,
        learning: ZoneLearningStore,
        store: ThermostatStateStore,
        temperatures: TemperatureStateStore,
        provider: ThermostatProvider,
        book: ControlBook,
        gate: LoadGate,
        writes: WriteGate,
        transaction: Transaction,
        dry_run: bool,
        clock: Callable[[], datetime],
        dispatcher: EventDispatcher = event_dispatcher,
    ) -> None:
        super().__init__(dispatcher=dispatcher)
        self._zones = zones
        self._intents = intents
        self._climate_settings = climate_settings
        self._learning = learning
        self._store = store
        self._temperatures = temperatures
        self._provider = provider
        self._book = book
        self._gate = gate
        self._writes = writes
        self._transaction = transaction
        self._dry_run = dry_run
        self._clock = clock

    @classmethod
    def init(cls) -> 'RunHeatingCycleUseCase':
        return cls(
            zones=ZoneRepository(),
            intents=RoomIntentReader.init(),
            climate_settings=ClimateSettingsRepository(),
            learning=ZoneLearningRepository(),
            store=thermostat_state_store,
            temperatures=temperature_state_store,
            provider=driver_registry,
            book=control_book,
            gate=GuardLoadGate.init(),
            writes=zone_write_gate,
            transaction=DatabaseTransaction(),
            dry_run=settings.TEPLO_DRY_RUN,
            clock=timezone.now,
        )

    def _execute(self, input_dto: RunHeatingCycleInputDTO) -> RunHeatingCycleOutputDTO:
        now = timezone.localtime(input_dto.now)
        with self._transaction():
            control = self._climate_settings.control()
            zones = self._zones.all_settings()
            learning = self._learning.all_records()
            intents = self._intents.read(now, clock_trusted=input_dto.clock_trusted)
        backed_up = self._run_backup(intents.rooms, zones, now)
        heated = self._watch_fires(intents, zones, moment=input_dto.monotonic, now=now)
        zone_intents = {zone.slug: intents.zone_intent(zone, backed_up=backed_up, heated=heated) for zone in zones}
        self._note_peak(intents.peak, zone_intents, now)
        cycle = CycleConditions(
            now=now,
            clock_trusted=input_dto.clock_trusted,
            control=control,
            outdoor=self._temperature(control.sensors.outdoor_slug),
        )
        held = self._gate.held_zones()
        runs = [
            self._plan(
                zone,
                self._conditions(zone, learning, zone_intents[zone.slug]),
                cycle,
                held=zone.slug in held,
                read_at=input_dto.monotonic,
            )
            for zone in zones
        ]
        permits = StartPermits(answers=self._gate.ask_starts(_starts(runs), now), gated=self._gate.gated_zones())
        return RunHeatingCycleOutputDTO(
            outcomes={
                zone.slug: self._run_zone(
                    zone,
                    self._conditions(zone, learning, zone_intents[zone.slug]),
                    cycle,
                    permits,
                    read_at=input_dto.monotonic,
                )
                for zone in zones
            },
        )

    def _conditions(
        self,
        zone: ZoneSettings,
        learning: dict[str, ZoneLearningRecord],
        intent: ZoneIntent,
    ) -> ZoneConditions:
        return ZoneConditions(
            air=self._temperature(zone.air_sensor_slug),
            learning=learning.get(zone.slug, ZoneLearningRecord.unlearned()),
            intent=intent,
            writes_live=zone.live_control and not self._dry_run,
        )

    def _run_backup(
        self,
        rooms: tuple[RoomClimateSettings, ...],
        zones: list[ZoneSettings],
        now: datetime,
    ) -> frozenset[str]:
        by_slug = {zone.slug: zone for zone in zones}
        backed_up: set[str] = set()
        for room in rooms:
            air = self._temperature(room.air_sensor_slug)
            previous = self._book.backup_active(room.slug)
            active = decide_backup_heat(previous, air, room.backup)
            self._book.remember_backup(room.slug, active)
            zone = None if room.backup.zone_slug is None else by_slug.get(room.backup.zone_slug)
            if zone is None:
                continue

            if active != previous:
                self._note_backup(room, zone, active, air, now=now)
            if active and room.backup.live:
                backed_up.add(zone.slug)
        return frozenset(backed_up)

    def _note_backup(
        self,
        room: RoomClimateSettings,
        zone: ZoneSettings,
        active: bool,
        air: Decimal | None,
        *,
        now: datetime,
    ) -> None:
        logger.info(
            'backup_heat_changed',
            room=room.slug,
            zone=zone.slug,
            active=active,
            air=None if air is None else str(air),
            live=room.backup.live,
        )
        if room.backup.live:
            return

        self._event_store.add_event(
            BackupHeatDryRun(
                room=room.slug,
                room_name=room.name,
                zone=zone.slug,
                active=active,
                air=air,
                setpoint=zone.setpoints.comfort,
                occurred_at=now,
            ),
        )

    def _note_peak(self, peak: PeakHold | None, zone_intents: dict[str, ZoneIntent], now: datetime) -> None:
        previous = self._book.peak()
        self._book.remember_peak(peak)
        if peak == previous:
            return

        if peak is None:
            live = previous is not None and previous.live
            logger.info('peak_floor_hold_ended', live=live)
            self._event_store.add_event(PeakFloorHoldEnded(live=live, occurred_at=now))
            return

        zones = tuple(sorted(slug for slug, intent in zone_intents.items() if intent.peak is not None))
        logger.info(
            'peak_floor_hold_started',
            until=None if peak.until is None else peak.until.isoformat(),
            live=peak.live,
            zones=list(zones),
        )
        self._event_store.add_event(
            PeakFloorHoldStarted(until=peak.until, live=peak.live, zones=zones, occurred_at=now)
        )

    def _watch_fires(
        self,
        intents: RoomIntents,
        zones: list[ZoneSettings],
        *,
        moment: float,
        now: datetime,
    ) -> frozenset[str]:
        burning: set[str] = set()
        for fireplace in _first_fireplace_of_each_room(intents.fireplaces):
            step = self._follow_fire(fireplace, _room_air_sensors(fireplace.room_slug, intents, zones), moment, now)
            if step.watch.burning and fireplace.live:
                burning.add(fireplace.room_slug)
        return intents.lit_rooms() | burning

    def _follow_fire(
        self,
        fireplace: FireplaceRecord,
        sensors: list[str],
        moment: float,
        now: datetime,
    ) -> FireStep:
        room = fireplace.room_slug
        step = follow_fire(
            self._book.fire(room),
            {slug: self._temperature(slug) for slug in sensors},
            moment=moment,
        )
        self._book.remember_fire(room, step.watch)
        if step.started:
            logger.info(
                'external_heat_started',
                room=room,
                rates={slug: str(rate) for slug, rate in step.rates.items()},
                live=fireplace.live,
            )
            self._event_store.add_event(
                ExternalHeatStarted(
                    room=room,
                    room_name=fireplace.room_name,
                    rates=dict(step.rates),
                    live=fireplace.live,
                    occurred_at=now,
                ),
            )
        if step.reason is not None:
            logger.info(
                'external_heat_ended',
                room=room,
                reason=step.reason.value,
                live=fireplace.live,
            )
            self._event_store.add_event(
                ExternalHeatEnded(
                    room=room,
                    room_name=fireplace.room_name,
                    reason=step.reason,
                    live=fireplace.live,
                    occurred_at=now,
                ),
            )
        return step

    def _plan(
        self,
        zone: ZoneSettings,
        conditions: ZoneConditions,
        cycle: CycleConditions,
        *,
        held: bool,
        read_at: float,
    ) -> ZoneRun:
        memory = fenced(self._book.zone(zone.slug), conditions.learning.resets)
        decision = decide_zone(zone, memory, conditions, cycle)
        snapshot = self._store.snapshot(zone.thermostat_slug)
        drive = plan_drive(
            decision.target,
            snapshot.state if snapshot.available else None,
            last_write_at=zone.last_command_at if conditions.writes_live else zone.last_dry_run_at,
            now=cycle.now,
            held=held,
            hands_off=conditions.intent.hands_off,
            slot_free=self._slot_free(zone, conditions, cycle.now, read_at=read_at),
        )
        return ZoneRun(zone=zone, memory=memory, conditions=conditions, decision=decision, drive=drive)

    def _slot_free(self, zone: ZoneSettings, conditions: ZoneConditions, now: datetime, *, read_at: float) -> bool:
        if not conditions.writes_live:
            return True

        return self._writes.allows(zone.slug, now, stamped_at=zone.last_command_at, read_at=read_at)

    def _run_zone(
        self,
        zone: ZoneSettings,
        conditions: ZoneConditions,
        cycle: CycleConditions,
        permits: StartPermits,
        *,
        read_at: float,
    ) -> ZoneCycleOutcome:
        try:
            return self._control_zone(zone, conditions, cycle, permits, read_at=read_at)
        except (OperationalError, ZoneNotFoundError) as error:
            logger.warning(
                'zone_cycle_failed',
                zone=zone.slug,
                error=str(error),
            )
            return ZoneCycleOutcome.FAILED

    def _control_zone(
        self,
        zone: ZoneSettings,
        conditions: ZoneConditions,
        cycle: CycleConditions,
        permits: StartPermits,
        *,
        read_at: float,
    ) -> ZoneCycleOutcome:
        run = self._plan(zone, conditions, cycle, held=zone.slug in self._gate.held_zones(), read_at=read_at)
        peak = conditions.intent.peak
        if run.decision.peak_held and peak is not None and peak.over(self._clock()):
            logger.info('zone_peak_hold_expired', zone=zone.slug)
            conditions = replace(conditions, intent=replace(conditions.intent, peak=None))
            run = self._plan(zone, conditions, cycle, held=zone.slug in self._gate.held_zones(), read_at=read_at)
        outcome = self._drive(run, permits, cycle.now, read_at=read_at)
        follow_up = follow_zone(zone, run.memory, run.decision, outcome, conditions, cycle)
        follow_up = self._journal_air_dry_run(zone, run.memory, follow_up, cycle.now)
        self._learn(zone, follow_up, conditions.learning, cycle)
        self._book.remember_zone(zone.slug, follow_up.memory)
        return outcome

    def _drive(self, run: ZoneRun, permits: StartPermits, now: datetime, *, read_at: float) -> ZoneCycleOutcome:
        if run.drive.outcome is not None:
            return run.drive.outcome

        if run.drive.starts:
            note = permits.note(run.zone.slug)
            if note is not None:
                self._event_store.add_event(note)
            if not permits.granted(run.zone.slug, writes_live=run.conditions.writes_live):
                return ZoneCycleOutcome.WAITING

        if not run.conditions.writes_live:
            return self._journal_dry_run(run.zone, run.drive.change, now)

        outcome = self._issue(run.zone, run.drive.change, now, read_at=read_at)
        if run.drive.starts and outcome in COMMAND_SENT:
            self._gate.note_started(run.zone.slug)
        return outcome

    def _journal_dry_run(self, zone: ZoneSettings, change: ThermostatChange, now: datetime) -> ZoneCycleOutcome:
        self._zones.mark_dry_run(zone.slug, now)
        self._event_store.add_event(ZoneCommandIssued(zone=zone.slug, change=change, dry_run=True, occurred_at=now))
        return ZoneCycleOutcome.DRY_RUN

    def _issue(
        self,
        zone: ZoneSettings,
        change: ThermostatChange,
        now: datetime,
        *,
        read_at: float,
    ) -> ZoneCycleOutcome:
        reservation = self._writes.reserve(zone.slug, now, stamped_at=zone.last_command_at, read_at=read_at)
        if reservation is None:
            logger.info('zone_write_held', zone=zone.slug)
            return ZoneCycleOutcome.THROTTLED

        with self._writes.stamping(reservation):
            self._zones.mark_commanded(zone.slug, now)
        try:
            thermostat = self._provider.thermostat(zone.thermostat_slug)
            written = self._writes.write(reservation, partial(_apply, thermostat, change))
        except DomainError as error:
            logger.warning(
                'zone_command_failed',
                zone=zone.slug,
                device=zone.thermostat_slug,
                error_code=error.error_code,
                detail=error.detail,
            )
            self._event_store.add_event(
                ZoneCommandFailed(
                    zone=zone.slug,
                    change=change,
                    error=error.detail,
                    error_code=error.error_code,
                    occurred_at=now,
                ),
            )
            return ZoneCycleOutcome.FAILED

        if not written:
            logger.info('zone_write_held', zone=zone.slug)
            return ZoneCycleOutcome.THROTTLED

        self._event_store.add_event(ZoneCommandIssued(zone=zone.slug, change=change, dry_run=False, occurred_at=now))
        return ZoneCycleOutcome.APPLIED

    def _journal_air_dry_run(
        self,
        zone: ZoneSettings,
        memory: ZoneMemory,
        follow_up: ZoneFollowUp,
        now: datetime,
    ) -> ZoneFollowUp:
        if follow_up.optimal_start is not None:
            self._event_store.add_event(follow_up.optimal_start)
        if follow_up.air_dry_run is None:
            return follow_up

        try:
            self._zones.mark_air_dry_run(zone.slug, now)
        except OperationalError as error:
            logger.warning(
                'zone_air_dry_run_stamp_failed',
                zone=zone.slug,
                error=str(error),
            )
            return hold_air_dry_run(follow_up, memory)

        self._event_store.add_event(follow_up.air_dry_run)
        return follow_up

    def _learn(
        self,
        zone: ZoneSettings,
        follow_up: ZoneFollowUp,
        learning: ZoneLearningRecord,
        cycle: CycleConditions,
    ) -> None:
        if follow_up.morning is not None:
            self._learn_morning(zone, follow_up.morning, learning, cycle.now)
        if follow_up.stop is not None:
            self._learn_stop(zone, follow_up.stop, learning, cycle.control)

    def _learn_morning(self, zone: ZoneSettings, morning: Morning, learning: ZoneLearningRecord, now: datetime) -> None:
        estimate = estimate_morning(morning)
        if estimate is None:
            logger.info('zone_morning_taught_nothing', zone=zone.slug, samples=len(morning.samples))
            return

        cap = morning_rate_cap(learning.heat_up, estimate.outdoor_bucket)
        if estimate.rate > cap:
            logger.info(
                'zone_morning_rejected',
                zone=zone.slug,
                rate=str(estimate.rate),
                cap=str(cap),
                outdoor_bucket=estimate.outdoor_bucket,
            )
            self._event_store.add_event(
                ZoneMorningRejected(
                    zone=zone.slug,
                    name=zone.name,
                    rate=estimate.rate,
                    cap=cap,
                    outdoor_bucket=estimate.outdoor_bucket,
                    dead_time_minutes=estimate.dead_time // MINUTE,
                    occurred_at=now,
                ),
            )
            return

        heat_up = learn_morning(learning.heat_up, estimate)
        try:
            saved = self._learning.save_heat_up(zone.slug, heat_up, resets=learning.resets)
        except OperationalError as error:
            logger.warning(
                'zone_morning_save_failed',
                zone=zone.slug,
                error=str(error),
            )
            return

        if not saved:
            logger.info('zone_learning_reset_meanwhile', zone=zone.slug)
            return

        logger.info(
            'zone_morning_learned',
            zone=zone.slug,
            dead_time_minutes=estimate.dead_time // MINUTE,
            rate=str(estimate.rate),
            outdoor_bucket=estimate.outdoor_bucket,
            mornings=heat_up.mornings,
        )

    def _learn_stop(
        self,
        zone: ZoneSettings,
        watch: StopWatch,
        learning: ZoneLearningRecord,
        control: ClimateControl,
    ) -> None:
        offset = learning.early_stop_offset_or(control.regulation.initial_early_stop_offset)
        learned = learn_early_stop_offset(offset, used=watch.offset, peak=watch.peak, target=watch.target)
        try:
            saved = self._learning.save_early_stop_offset(zone.slug, learned, resets=learning.resets)
        except OperationalError as error:
            logger.warning(
                'zone_early_stop_offset_save_failed',
                zone=zone.slug,
                error=str(error),
            )
            return

        if not saved:
            logger.info('zone_learning_reset_meanwhile', zone=zone.slug)
            return

        logger.info(
            'zone_early_stop_offset_learned',
            zone=zone.slug,
            target=str(watch.target),
            used=str(watch.offset),
            peak=str(watch.peak),
            offset=str(learned),
        )

    def _temperature(self, slug: str | None) -> Decimal | None:
        if slug is None:
            return None

        snapshot = self._temperatures.snapshot(slug)
        if not snapshot.available or snapshot.state is None:
            return None

        return snapshot.state.temperature


def _apply(thermostat: FloorThermostat, change: ThermostatChange) -> None:
    if change.power is not None:
        thermostat.set_power(change.power)
    if change.mode is not None:
        thermostat.set_mode(change.mode)
    if change.setpoint is not None:
        thermostat.set_setpoint(change.setpoint)


def _starts(runs: list[ZoneRun]) -> list[ZoneStart]:
    return [ZoneStart(zone=run.zone.slug, writes_live=run.conditions.writes_live) for run in runs if run.drive.starts]


def _first_fireplace_of_each_room(fireplaces: tuple[FireplaceRecord, ...]) -> list[FireplaceRecord]:
    rooms: dict[str, FireplaceRecord] = {}
    for fireplace in fireplaces:
        rooms.setdefault(fireplace.room_slug, fireplace)
    return list(rooms.values())


def _room_air_sensors(room: str, intents: RoomIntents, zones: list[ZoneSettings]) -> list[str]:
    sensors = {zone.air_sensor_slug for zone in zones if zone.room_slug == room and zone.air_sensor_slug is not None}
    climate = next((climate for climate in intents.rooms if climate.slug == room), None)
    if climate is not None and climate.air_sensor_slug is not None:
        sensors.add(climate.air_sensor_slug)
    return sorted(sensors)
