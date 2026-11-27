import hashlib
from dataclasses import dataclass

from apps.tariffs.domain.energy import PhasePlan
from apps.tariffs.domain.tariff import TariffBook

BASIS_LENGTH = 16


def energy_basis(plan: PhasePlan, book: TariffBook) -> str:
    schedules = sorted(
        (
            schedule.valid_from.isoformat(),
            str(schedule.t1_price),
            str(schedule.t2_price),
            ','.join(sorted(f'{peak.start.isoformat()}-{peak.end.isoformat()}' for peak in schedule.peaks)),
        )
        for schedule in book.schedules
    )
    canonical = '#'.join((plan.key, str(book.zone), *(';'.join(schedule) for schedule in schedules)))
    return hashlib.sha256(canonical.encode()).hexdigest()[:BASIS_LENGTH]


@dataclass(frozen=True, kw_only=True)
class EnergyBasis:
    book: TariffBook
    plan: PhasePlan
    key: str

    @classmethod
    def of(cls, book: TariffBook, plan: PhasePlan) -> 'EnergyBasis':
        return cls(book=book, plan=plan, key=energy_basis(plan, book))
