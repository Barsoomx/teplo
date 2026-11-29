import hashlib
from dataclasses import dataclass
from datetime import date

from apps.tariffs.domain.energy import PhasePlan
from apps.tariffs.domain.tariff import DAY, TariffBook, day_start

BASIS_LENGTH = 16


@dataclass(frozen=True, kw_only=True)
class EnergyBasis:
    book: TariffBook
    plan: PhasePlan

    def day_key(self, day: date) -> str:
        start, end = day_start(day, self.book.zone), day_start(day + DAY, self.book.zone)
        schedules = (
            ';'.join(
                (
                    schedule.valid_from.isoformat(),
                    str(schedule.t1_price),
                    str(schedule.t2_price),
                    ','.join(sorted(f'{peak.start.isoformat()}-{peak.end.isoformat()}' for peak in schedule.peaks)),
                ),
            )
            for schedule in self.book.schedules_between(start, end)
        )
        canonical = '#'.join((self.plan.key_between(start, end), str(self.book.zone), *schedules))
        return hashlib.sha256(canonical.encode()).hexdigest()[:BASIS_LENGTH]
