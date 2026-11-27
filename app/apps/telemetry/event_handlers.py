from dataclasses import asdict

from apps.climate.domain.events import (
    AirControlDryRun,
    BackupHeatDryRun,
    ExternalHeatEnded,
    ExternalHeatStarted,
    FireplaceMarkCleared,
    FireplaceMarked,
    GuestsCleared,
    GuestsSet,
    OccupancyDryRun,
    OptimalStartDryRun,
    PeakFloorHoldEnded,
    PeakFloorHoldStarted,
    RoomOverridden,
    RoomOverrideCleared,
    SourceCommandFailed,
    SourceCommandIssued,
    SourceManualChange,
    ZoneBoosted,
    ZoneCommandFailed,
    ZoneCommandIssued,
    ZoneLearningReset,
    ZoneManualChange,
    ZoneMorningRejected,
)
from apps.core.domain.events import DomainEvent, domain_event_handler
from apps.devices.domain.events import DeviceAvailabilityChanged
from apps.notifications.domain.events import AlertCleared, AlertRaised
from apps.power.domain.events import (
    EvChargingStarted,
    EvChargingStopped,
    LoadCommandFailed,
    LoadPhaseLearned,
    LoadRestored,
    LoadRestoredDryRun,
    LoadShed,
    LoadShedDryRun,
    LoadShedOverridden,
    PhaseCalmed,
    PhaseOverloaded,
    StartWouldWaitDryRun,
)
from apps.presence.domain.events import RoomOccupancyChanged
from apps.tariffs.domain.events import EnergyReported
from apps.tariffs.domain.report import ENERGY
from apps.telemetry.repositories.journal import JournalRepository


def _payload(event: DomainEvent) -> dict[str, object]:
    payload = asdict(event)
    payload.pop('occurred_at')
    return payload


def _journal(kind: str, subject: str, event: DomainEvent) -> None:
    JournalRepository.add(kind=kind, subject=subject, payload=_payload(event), created_at=event.occurred_at)


@domain_event_handler(DeviceAvailabilityChanged)
def journal_device_availability(event: DeviceAvailabilityChanged) -> None:
    JournalRepository.add(
        kind='device_availability_changed',
        subject=event.slug,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(ZoneCommandIssued)
def journal_zone_command(event: ZoneCommandIssued) -> None:
    JournalRepository.add(
        kind='zone_command_issued',
        subject=event.zone,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(ZoneCommandFailed)
def journal_zone_command_failure(event: ZoneCommandFailed) -> None:
    JournalRepository.add(
        kind='zone_command_failed',
        subject=event.zone,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(ZoneBoosted)
def journal_zone_boost(event: ZoneBoosted) -> None:
    JournalRepository.add(
        kind='zone_boosted',
        subject=event.zone,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(ZoneManualChange)
def journal_zone_manual_change(event: ZoneManualChange) -> None:
    _journal('zone_manual_change', event.zone, event)


@domain_event_handler(SourceCommandIssued)
def journal_source_command(event: SourceCommandIssued) -> None:
    _journal('source_command_issued', event.source, event)


@domain_event_handler(SourceCommandFailed)
def journal_source_command_failure(event: SourceCommandFailed) -> None:
    _journal('source_command_failed', event.source, event)


@domain_event_handler(SourceManualChange)
def journal_source_manual_change(event: SourceManualChange) -> None:
    _journal('source_manual_change', event.source, event)


@domain_event_handler(AirControlDryRun)
def journal_air_control_dry_run(event: AirControlDryRun) -> None:
    JournalRepository.add(
        kind='air_control_dry_run',
        subject=event.zone,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(OptimalStartDryRun)
def journal_optimal_start_dry_run(event: OptimalStartDryRun) -> None:
    JournalRepository.add(
        kind='optimal_start_dry_run',
        subject=event.zone,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(BackupHeatDryRun)
def journal_backup_heat_dry_run(event: BackupHeatDryRun) -> None:
    JournalRepository.add(
        kind='backup_heat_dry_run',
        subject=event.zone,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(PeakFloorHoldStarted)
def journal_peak_floor_hold_started(event: PeakFloorHoldStarted) -> None:
    _journal('peak_floor_hold_started', '', event)


@domain_event_handler(PeakFloorHoldEnded)
def journal_peak_floor_hold_ended(event: PeakFloorHoldEnded) -> None:
    _journal('peak_floor_hold_ended', '', event)


@domain_event_handler(GuestsSet)
def journal_guests_set(event: GuestsSet) -> None:
    _journal('guests_set', '', event)


@domain_event_handler(GuestsCleared)
def journal_guests_cleared(event: GuestsCleared) -> None:
    _journal('guests_cleared', '', event)


@domain_event_handler(RoomOverridden)
def journal_room_overridden(event: RoomOverridden) -> None:
    _journal('room_overridden', event.room, event)


@domain_event_handler(RoomOverrideCleared)
def journal_room_override_cleared(event: RoomOverrideCleared) -> None:
    _journal('room_override_cleared', event.room, event)


@domain_event_handler(RoomOccupancyChanged)
def journal_room_occupancy_changed(event: RoomOccupancyChanged) -> None:
    _journal('room_occupancy_changed', event.room, event)


@domain_event_handler(OccupancyDryRun)
def journal_occupancy_dry_run(event: OccupancyDryRun) -> None:
    _journal('occupancy_dry_run', event.source, event)


@domain_event_handler(FireplaceMarked)
def journal_fireplace_marked(event: FireplaceMarked) -> None:
    _journal('fireplace_marked', event.fireplace, event)


@domain_event_handler(FireplaceMarkCleared)
def journal_fireplace_mark_cleared(event: FireplaceMarkCleared) -> None:
    _journal('fireplace_mark_cleared', event.fireplace, event)


@domain_event_handler(ExternalHeatStarted)
def journal_external_heat_started(event: ExternalHeatStarted) -> None:
    _journal('external_heat_started', event.room, event)


@domain_event_handler(ExternalHeatEnded)
def journal_external_heat_ended(event: ExternalHeatEnded) -> None:
    _journal('external_heat_ended', event.room, event)


@domain_event_handler(ZoneMorningRejected)
def journal_zone_morning_rejected(event: ZoneMorningRejected) -> None:
    _journal('zone_morning_rejected', event.zone, event)


@domain_event_handler(ZoneLearningReset)
def journal_zone_learning_reset(event: ZoneLearningReset) -> None:
    _journal('zone_learning_reset', event.zone, event)


@domain_event_handler(AlertRaised)
def journal_alert_raised(event: AlertRaised) -> None:
    JournalRepository.add(
        kind='alert_raised',
        subject=event.subject,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(AlertCleared)
def journal_alert_cleared(event: AlertCleared) -> None:
    JournalRepository.add(
        kind='alert_cleared',
        subject=event.subject,
        payload=_payload(event),
        created_at=event.occurred_at,
    )


@domain_event_handler(PhaseOverloaded)
def journal_phase_overload(event: PhaseOverloaded) -> None:
    _journal('phase_overload', event.phase, event)


@domain_event_handler(PhaseCalmed)
def journal_phase_calm(event: PhaseCalmed) -> None:
    _journal('phase_calm', event.phase, event)


@domain_event_handler(LoadShed)
def journal_load_shed(event: LoadShed) -> None:
    _journal('load_shed', event.load, event)


@domain_event_handler(LoadShedDryRun)
def journal_load_shed_dry_run(event: LoadShedDryRun) -> None:
    _journal('load_shed_dry_run', event.load, event)


@domain_event_handler(LoadRestored)
def journal_load_restored(event: LoadRestored) -> None:
    _journal('load_restored', event.load, event)


@domain_event_handler(LoadRestoredDryRun)
def journal_load_restored_dry_run(event: LoadRestoredDryRun) -> None:
    _journal('load_restored_dry_run', event.load, event)


@domain_event_handler(LoadShedOverridden)
def journal_load_shed_overridden(event: LoadShedOverridden) -> None:
    _journal('load_shed_overridden', event.load, event)


@domain_event_handler(LoadCommandFailed)
def journal_load_command_failure(event: LoadCommandFailed) -> None:
    _journal('load_command_failed', event.load, event)


@domain_event_handler(StartWouldWaitDryRun)
def journal_start_would_wait_dry_run(event: StartWouldWaitDryRun) -> None:
    _journal('start_would_wait_dry_run', event.load, event)


@domain_event_handler(LoadPhaseLearned)
def journal_load_phase_learned(event: LoadPhaseLearned) -> None:
    _journal('load_phase_learned', event.load, event)


@domain_event_handler(EvChargingStarted)
def journal_ev_charging_started(event: EvChargingStarted) -> None:
    _journal('ev_charging_started', event.phase, event)


@domain_event_handler(EvChargingStopped)
def journal_ev_charging_stopped(event: EvChargingStopped) -> None:
    _journal('ev_charging_stopped', event.phase, event)


@domain_event_handler(EnergyReported)
def journal_energy_reported(event: EnergyReported) -> None:
    report = event.report
    forecast = report.forecast
    JournalRepository.add(
        kind='energy_reported',
        subject=ENERGY,
        payload={
            'day': report.day.isoformat(),
            't1_kwh': str(report.amount.t1_kwh),
            't2_kwh': str(report.amount.t2_kwh),
            'cost': str(report.amount.cost),
            'corrected': report.corrected,
            'coverage': None if report.coverage is None else str(report.coverage),
            'since': None if report.since is None else report.since.isoformat(),
            'since_cost': None if report.since_cost is None else str(report.since_cost),
            'forecast_cost': None if forecast is None else str(forecast.amount.cost),
            'forecast_basis': None if forecast is None else forecast.basis.value,
        },
        created_at=event.occurred_at,
    )
