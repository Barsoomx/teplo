from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.basis import EnergyBasis
from apps.tariffs.domain.energy import EnergyAmount, EnergyTally, MinuteSample, PhasePlan
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule
from apps.tariffs.services.energy_ledger import EnergyLedger, EnergyLedgers
from apps.tariffs.stubs import EnergyDayStoreStub, EnergySampleSourceStub, PhasePlanSourceStub, TariffStoreStub

MOSCOW = ZoneInfo('Europe/Moscow')
PLAN = PhasePlan(clamped=('l1',), estimated=None, base_amps=Decimal(0), plugs=(), units=(), voltage=Decimal(240))
BOOK = TariffBook(
    schedules=(
        TariffSchedule(
            name='Т1 6–10',
            valid_from=datetime(2026, 11, 1, tzinfo=MOSCOW),
            t1_price=Decimal('10.00'),
            t2_price=Decimal('5.00'),
            peaks=(PeakInterval(start=time(6), end=time(10)),),
        ),
    ),
    zone=MOSCOW,
)
KEY = EnergyBasis.of(BOOK, PLAN).key
STORED = EnergyTally(
    amount=EnergyAmount(t1_kwh=Decimal('10.000'), t2_kwh=Decimal('30.000'), cost=Decimal('250.00')),
    covered_minutes=1440,
    span_minutes=1440,
)
COMPUTED_AT = datetime(2026, 11, 22, 0, 15, tzinfo=MOSCOW)
EVENING = datetime(2026, 11, 20, 23, 59, tzinfo=MOSCOW)
NOW = datetime(2026, 11, 22, 7, 0, tzinfo=MOSCOW)
POINT_ONE = MinuteSample(phases={'l1': Decimal(25)})


def _day(day: date, *, basis: str = KEY, closed: bool = True) -> EnergyDayRecord:
    return EnergyDayRecord(day=day, tally=STORED, basis=basis, closed=closed, computed_at=COMPUTED_AT)


def _ledger(records: dict[date, EnergyDayRecord]) -> tuple[EnergyLedger, EnergySampleSourceStub]:
    samples = EnergySampleSourceStub(
        samples={
            EVENING: POINT_ONE,
            datetime(2026, 11, 21, 12, 0, tzinfo=MOSCOW): POINT_ONE,
            datetime(2026, 11, 22, 6, 30, tzinfo=MOSCOW): POINT_ONE,
        },
    )
    ledgers = EnergyLedgers(
        tariffs=TariffStoreStub(book=BOOK),
        plans=PhasePlanSourceStub(plan=PLAN),
        samples=samples,
        days=EnergyDayStoreStub(records=records),
    )
    return ledgers.open(date(2026, 11, 20), date(2026, 11, 22)), samples


@pytest.fixture
def f_settled() -> tuple[EnergyLedger, EnergySampleSourceStub]:
    return _ledger({date(2026, 11, 21): _day(date(2026, 11, 21))})


@pytest.fixture
def f_stale() -> tuple[EnergyLedger, EnergySampleSourceStub]:
    return _ledger(
        {date(2026, 11, 21): _day(date(2026, 11, 21), basis='older'), date(2026, 11, 22): _day(date(2026, 11, 22))},
    )


def test_ledger_takes_a_closed_day_from_its_row_and_counts_the_partial_days_from_the_samples(
    f_settled: tuple[EnergyLedger, EnergySampleSourceStub],
) -> None:
    ledger, samples = f_settled

    tally = ledger.between(EVENING, NOW)

    assert (tally, samples.reads) == (
        EnergyTally(
            amount=EnergyAmount(t1_kwh=Decimal('10.1'), t2_kwh=Decimal('30.1'), cost=Decimal('251.50')),
            covered_minutes=1442,
            span_minutes=1441 + 7 * 60,
        ),
        [(EVENING, datetime(2026, 11, 21, tzinfo=MOSCOW)), (datetime(2026, 11, 22, tzinfo=MOSCOW), NOW)],
    )


def test_ledger_counts_again_a_day_whose_row_has_another_basis_or_is_still_open(
    f_stale: tuple[EnergyLedger, EnergySampleSourceStub],
) -> None:
    ledger, samples = f_stale

    tally = ledger.between(datetime(2026, 11, 21, tzinfo=MOSCOW), NOW)

    assert (tally.amount, samples.reads) == (
        EnergyAmount(t1_kwh=Decimal('0.1'), t2_kwh=Decimal('0.1'), cost=Decimal('1.5')),
        [
            (datetime(2026, 11, 21, tzinfo=MOSCOW), datetime(2026, 11, 22, tzinfo=MOSCOW)),
            (datetime(2026, 11, 22, tzinfo=MOSCOW), NOW),
        ],
    )


def test_ledger_counts_each_span_from_the_samples_once(f_settled: tuple[EnergyLedger, EnergySampleSourceStub]) -> None:
    ledger, samples = f_settled

    ledger.between(EVENING, NOW)
    ledger.between(NOW - timedelta(hours=1), NOW)
    ledger.between(datetime(2026, 11, 22, tzinfo=MOSCOW), NOW)

    assert samples.reads == [
        (EVENING, datetime(2026, 11, 21, tzinfo=MOSCOW)),
        (datetime(2026, 11, 22, tzinfo=MOSCOW), NOW),
        (NOW - timedelta(hours=1), NOW),
    ]
