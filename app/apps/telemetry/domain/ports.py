from datetime import datetime
from typing import Protocol

from apps.power.domain.estimate import EstimateMean


class JournalWriter(Protocol):
    def add(self, kind: str, subject: str, payload: dict[str, object], created_at: datetime) -> None: ...


class PhaseEstimates(Protocol):
    def capture_estimates(self) -> tuple[EstimateMean, ...]: ...
