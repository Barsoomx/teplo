from dataclasses import dataclass
from datetime import datetime

from apps.climate.domain.floor_policy import ThermostatTarget
from apps.climate.domain.zone import ZoneSettings


@dataclass(frozen=True, kw_only=True)
class PeakHold:
    until: datetime | None
    live: bool

    def over(self, now: datetime) -> bool:
        return self.until is not None and now >= self.until


def peak_held_target(zone: ZoneSettings, target: ThermostatTarget, peak: PeakHold | None) -> ThermostatTarget:
    if peak is None or not peak.live or not target.power or target.setpoint is None:
        return target

    if target.setpoint <= zone.setpoints.idle:
        return target

    return ThermostatTarget(power=True, setpoint=zone.setpoints.idle)
