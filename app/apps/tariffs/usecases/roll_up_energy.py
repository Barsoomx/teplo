from dataclasses import dataclass
from datetime import date, datetime, timedelta

import structlog
from django.utils import timezone

from apps.core.domain.usecases.base import BaseUseCase
from apps.tariffs.domain.ports import EnergyDayRecord, EnergyDayStore, EnergySampleSource, PhasePlanSource
from apps.tariffs.domain.tariff import DAY, day_start
from apps.tariffs.repositories.energy_day import EnergyDayRepository
from apps.tariffs.repositories.energy_sample import EnergySampleRepository
from apps.tariffs.services.energy_ledger import EnergyLedger, EnergyLedgers
from apps.tariffs.services.phase_plan import PhasePlanReader

logger = structlog.get_logger(__name__)

DAYS_CLOSED_PER_RUN = 4
CLOSE_AFTER = timedelta(minutes=10)


@dataclass(frozen=True, kw_only=True)
class RollUpEnergyInputDTO:
    now: datetime


@dataclass(frozen=True, kw_only=True)
class RollUpEnergyOutputDTO:
    closed: tuple[date, ...]
    today: date | None


class RollUpEnergyUseCase(BaseUseCase[RollUpEnergyInputDTO, RollUpEnergyOutputDTO]):
    def __init__(
        self,
        ledgers: EnergyLedgers,
        plans: PhasePlanSource,
        samples: EnergySampleSource,
        days: EnergyDayStore,
    ) -> None:
        super().__init__()
        self._ledgers = ledgers
        self._plans = plans
        self._samples = samples
        self._days = days

    @classmethod
    def init(cls) -> 'RollUpEnergyUseCase':
        return cls(
            ledgers=EnergyLedgers.init(),
            plans=PhasePlanReader.init(),
            samples=EnergySampleRepository(),
            days=EnergyDayRepository(),
        )

    def _execute(self, input_dto: RollUpEnergyInputDTO) -> RollUpEnergyOutputDTO:
        now = timezone.localtime(input_dto.now)
        first_at = self._samples.first_sample_at(self._plans.plan())
        if first_at is None:
            return RollUpEnergyOutputDTO(closed=(), today=None)

        today = now.date()
        first = timezone.localtime(first_at).date()
        ledger = self._ledgers.open(first, today)
        closing = _days_to_close(ledger, first, today, now)
        for day in closing:
            self._save(ledger, day, day_start(day + DAY, ledger.basis.book.zone), now, closed=True)
        self._save(ledger, today, now, now, closed=False)
        if closing:
            logger.info(
                'energy_days_closed',
                first=closing[0].isoformat(),
                last=closing[-1].isoformat(),
                days=len(closing),
            )
        return RollUpEnergyOutputDTO(closed=closing, today=today)

    def _save(self, ledger: EnergyLedger, day: date, end: datetime, now: datetime, *, closed: bool) -> None:
        self._days.save(
            EnergyDayRecord(
                day=day,
                tally=ledger.counted(day_start(day, ledger.basis.book.zone), end),
                basis=ledger.basis.key,
                closed=closed,
                computed_at=now,
            ),
        )


def _days_to_close(ledger: EnergyLedger, first: date, today: date, now: datetime) -> tuple[date, ...]:
    pending = [
        day for day in (first + offset * DAY for offset in range((today - first).days)) if _due(ledger, day, now)
    ]
    return tuple(pending[:DAYS_CLOSED_PER_RUN])


def _due(ledger: EnergyLedger, day: date, now: datetime) -> bool:
    record = ledger.stored(day)
    if record is not None and ledger.settled(record):
        return False

    return now >= day_start(day + DAY, ledger.basis.book.zone) + CLOSE_AFTER
