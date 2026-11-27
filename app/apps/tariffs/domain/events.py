from dataclasses import dataclass

from apps.core.domain.events import DomainEvent
from apps.tariffs.domain.report import EnergyReport


@dataclass(frozen=True, kw_only=True)
class EnergyReported(DomainEvent):
    report: EnergyReport
