from datetime import datetime

from apps.power.domain.estimate import EstimateMean

JournalLine = tuple[str, str, dict[str, object], datetime]


class JournalWriterStub:
    def __init__(self, errors: tuple[Exception, ...]) -> None:
        self._errors = errors
        self._attempts = 0
        self._lines: list[JournalLine] = []

    @property
    def lines(self) -> list[JournalLine]:
        return self._lines

    def add(self, kind: str, subject: str, payload: dict[str, object], created_at: datetime) -> None:
        self._attempts += 1
        if self._attempts <= len(self._errors):
            raise self._errors[self._attempts - 1]

        self._lines.append((kind, subject, payload, created_at))


class PhaseEstimatesStub:
    def __init__(self, estimates: tuple[EstimateMean, ...]) -> None:
        self._estimates = estimates

    def capture_estimates(self) -> tuple[EstimateMean, ...]:
        estimates = self._estimates
        self._estimates = ()
        return estimates
