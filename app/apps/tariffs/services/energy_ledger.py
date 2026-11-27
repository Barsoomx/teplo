from collections.abc import Mapping
from datetime import date, datetime

from apps.tariffs.domain.basis import EnergyBasis
from apps.tariffs.domain.energy import NO_TALLY, EnergyTally, tally_energy
from apps.tariffs.domain.ports import EnergyDayRecord, EnergyDayStore, EnergySampleSource, PhasePlanSource, TariffStore
from apps.tariffs.domain.tariff import DAY, day_start, local_days
from apps.tariffs.repositories.energy_day import EnergyDayRepository
from apps.tariffs.repositories.energy_sample import EnergySampleRepository
from apps.tariffs.repositories.tariff_schedule import TariffScheduleRepository
from apps.tariffs.services.phase_plan import PhasePlanReader


class EnergyLedger:
    def __init__(
        self,
        basis: EnergyBasis,
        samples: EnergySampleSource,
        stored: Mapping[date, EnergyDayRecord],
        counted: dict[tuple[datetime, datetime], EnergyTally],
    ) -> None:
        self._basis = basis
        self._samples = samples
        self._stored = stored
        self._counted = counted

    @property
    def basis(self) -> EnergyBasis:
        return self._basis

    def between(self, start: datetime, end: datetime) -> EnergyTally:
        tally = NO_TALLY
        zone = self._basis.book.zone
        for day in local_days(start, end, zone):
            opens, closes = day_start(day, zone), day_start(day + DAY, zone)
            low, high = max(start, opens), min(end, closes)
            if low >= high:
                continue

            record = self._stored.get(day)
            if record is not None and low == opens and high == closes and self.settled(record):
                tally = tally.plus(record.tally)
            else:
                tally = tally.plus(self.counted(low, high))
        return tally

    def counted(self, start: datetime, end: datetime) -> EnergyTally:
        key = (start, end)
        if key not in self._counted:
            plan = self._basis.plan
            self._counted[key] = tally_energy(
                self._samples.minute_samples(start, end, plan),
                plan,
                self._basis.book.segments(start, end),
                start=start,
                end=end,
            )
        return self._counted[key]

    def stored(self, day: date) -> EnergyDayRecord | None:
        return self._stored.get(day)

    def settled(self, record: EnergyDayRecord) -> bool:
        return record.closed and record.basis == self._basis.key


class EnergyLedgers:
    def __init__(
        self,
        tariffs: TariffStore,
        plans: PhasePlanSource,
        samples: EnergySampleSource,
        days: EnergyDayStore,
    ) -> None:
        self._tariffs = tariffs
        self._plans = plans
        self._samples = samples
        self._days = days

    @classmethod
    def init(cls) -> 'EnergyLedgers':
        return cls(
            tariffs=TariffScheduleRepository(),
            plans=PhasePlanReader.init(),
            samples=EnergySampleRepository(),
            days=EnergyDayRepository(),
        )

    def open(self, first: date, last: date) -> EnergyLedger:
        return EnergyLedger(
            basis=EnergyBasis.of(self._tariffs.book(), self._plans.plan()),
            samples=self._samples,
            stored=self._days.days(first, last),
            counted={},
        )
