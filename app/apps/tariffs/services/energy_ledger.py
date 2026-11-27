from collections.abc import Mapping
from datetime import date, datetime

from apps.tariffs.domain.basis import EnergyBasis
from apps.tariffs.domain.energy import NO_TALLY, EnergyTally, tally_energy, uncovered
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
        first_day: date | None,
        counted: dict[tuple[datetime, datetime], EnergyTally],
        pending: set[date],
    ) -> None:
        self._basis = basis
        self._samples = samples
        self._stored = stored
        self._first_day = first_day
        self._counted = counted
        self._pending = pending

    @property
    def basis(self) -> EnergyBasis:
        return self._basis

    @property
    def first_day(self) -> date | None:
        return self._first_day

    @property
    def pending(self) -> frozenset[date]:
        return frozenset(self._pending)

    def between(self, start: datetime, end: datetime) -> EnergyTally:
        if self._first_day is None:
            return uncovered(start, end)

        zone = self._basis.book.zone
        first = day_start(self._first_day, zone)
        tally = uncovered(start, min(end, first)) if start < first else NO_TALLY
        for day in local_days(max(start, first), end, zone):
            opens, closes = day_start(day, zone), day_start(day + DAY, zone)
            low, high = max(start, opens), min(end, closes)
            if low >= high:
                continue

            tally = tally.plus(self._day(day, low, high, whole=low == opens and high == closes))
        return tally

    def counted(self, start: datetime, end: datetime) -> EnergyTally:
        key = (start, end)
        if key not in self._counted:
            plan = self._basis.plan
            book = self._basis.book
            self._counted[key] = tally_energy(
                self._samples.minute_samples(start, end, plan),
                plan,
                book.segments(start, end),
                start=start,
                end=end,
                zone=book.zone,
            )
        return self._counted[key]

    def stored(self, day: date) -> EnergyDayRecord | None:
        return self._stored.get(day)

    def settled(self, record: EnergyDayRecord) -> bool:
        return record.closed and record.basis == self._basis.day_key(record.day)

    def _day(self, day: date, low: datetime, high: datetime, *, whole: bool) -> EnergyTally:
        if not whole:
            return self.counted(low, high)

        record = self._stored.get(day)
        if record is not None and self.settled(record):
            return record.tally

        self._pending.add(day)
        return uncovered(low, high)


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
        plan = self._plans.plan()
        book = self._tariffs.book()
        first_minute = self._samples.first_minute(plan)
        return EnergyLedger(
            basis=EnergyBasis(book=book, plan=plan),
            samples=self._samples,
            stored=self._days.days(first, last),
            first_day=None if first_minute is None else first_minute.astimezone(book.zone).date(),
            counted={},
            pending=set(),
        )
