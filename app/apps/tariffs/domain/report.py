from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal

from apps.tariffs.domain.energy import EnergyAmount
from apps.tariffs.domain.meter import EnergyForecast

REPORT_AT = time(10, 5)
ENERGY = 'energy'
WHOLE_PERCENT = Decimal(1)
ALL_SEEN = 100


@dataclass(frozen=True, kw_only=True)
class ReportSchedule:
    live: bool
    report_at: time
    reported_on: date | None

    def due(self, now: datetime) -> bool:
        return (
            self.live and now.time() >= self.report_at and (self.reported_on is None or self.reported_on < now.date())
        )


@dataclass(frozen=True, kw_only=True)
class EnergyReport:
    day: date
    amount: EnergyAmount
    corrected: bool
    coverage: Decimal | None
    since: datetime | None
    since_cost: Decimal | None
    forecast: EnergyForecast | None

    @property
    def seen_percent(self) -> int | None:
        if self.coverage is None:
            return None

        percent = int((self.coverage * 100).quantize(WHOLE_PERCENT, rounding=ROUND_HALF_UP))
        return None if percent >= ALL_SEEN else percent
