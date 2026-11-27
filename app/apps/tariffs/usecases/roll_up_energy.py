from dataclasses import dataclass
from datetime import date, datetime, timedelta

import structlog
from django.utils import timezone

from apps.core.domain.usecases.base import BaseUseCase
from apps.tariffs.domain.ports import EnergyDayRecord, EnergyDayStore
from apps.tariffs.domain.tariff import DAY, day_start
from apps.tariffs.repositories.energy_day import EnergyDayRepository
from apps.tariffs.services.energy_ledger import EnergyLedger, EnergyLedgers

logger = structlog.get_logger(__name__)

DAYS_CLOSED_PER_RUN = 4
CLOSE_AFTER = timedelta(minutes=10)
EARLIEST = date(2000, 1, 1)


@dataclass(frozen=True, kw_only=True)
class RollUpEnergyInputDTO:
    now: datetime
    clock_trusted: bool


@dataclass(frozen=True, kw_only=True)
class RollUpEnergyOutputDTO:
    closed: tuple[date, ...]
    today: date | None


class RollUpEnergyUseCase(BaseUseCase[RollUpEnergyInputDTO, RollUpEnergyOutputDTO]):
    def __init__(self, ledgers: EnergyLedgers, days: EnergyDayStore) -> None:
        super().__init__()
        self._ledgers = ledgers
        self._days = days

    @classmethod
    def init(cls) -> 'RollUpEnergyUseCase':
        return cls(ledgers=EnergyLedgers.init(), days=EnergyDayRepository())

    def _execute(self, input_dto: RollUpEnergyInputDTO) -> RollUpEnergyOutputDTO:
        if not input_dto.clock_trusted:
            return RollUpEnergyOutputDTO(closed=(), today=None)

        now = timezone.localtime(input_dto.now)
        today = now.date()
        ledger = self._ledgers.open(EARLIEST, today)
        first = ledger.first_day
        if first is None:
            return RollUpEnergyOutputDTO(closed=(), today=None)

        closing = _days_to_close(ledger, first, today, now)
        zone = ledger.basis.book.zone
        for day in closing:
            self._save(ledger, day, day_start(day + DAY, zone), now, closed=True)
        self._save(ledger, today, now, now, closed=False)
        if closing:
            logger.info(
                'energy_days_closed',
                first=min(closing).isoformat(),
                last=max(closing).isoformat(),
                days=len(closing),
            )
        return RollUpEnergyOutputDTO(closed=closing, today=today)

    def _save(self, ledger: EnergyLedger, day: date, end: datetime, now: datetime, *, closed: bool) -> None:
        self._days.save(
            EnergyDayRecord(
                day=day,
                tally=ledger.counted(day_start(day, ledger.basis.book.zone), end),
                basis=ledger.basis.day_key(day),
                closed=closed,
                computed_at=now,
            ),
        )


def _days_to_close(ledger: EnergyLedger, first: date, today: date, now: datetime) -> tuple[date, ...]:
    newest_first = (today - offset * DAY for offset in range(1, (today - first).days + 1))
    return tuple(day for day in newest_first if _due(ledger, day, now))[:DAYS_CLOSED_PER_RUN]


def _due(ledger: EnergyLedger, day: date, now: datetime) -> bool:
    record = ledger.stored(day)
    if record is not None and ledger.settled(record):
        return False

    return now >= day_start(day + DAY, ledger.basis.book.zone) + CLOSE_AFTER
