from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.basis import EnergyBasis
from apps.tariffs.domain.energy import NO_HOURS, EnergyAmount, EnergyTally, MinuteSample, PhasePlan
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule
from apps.tariffs.services.energy_ledger import EnergyLedger, EnergyLedgers
from apps.tariffs.stubs import EnergyDayStoreStub, EnergySampleSourceStub, PhasePlanSourceStub, TariffStoreStub

MOSCOW = ZoneInfo('Europe/Moscow')
PLAN = PhasePlan(
    clamped=('l1',),
    estimated=None,
    base_amps=Decimal(0),
    plugs=(),
    units=(),
    floors=(),
    voltage=Decimal(240),
)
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
BASIS = EnergyBasis(book=BOOK, plan=PLAN)
STORED = EnergyTally(
    amount=EnergyAmount(t1_kwh=Decimal('10.000'), t2_kwh=Decimal('30.000'), cost=Decimal('250.00')),
    covered_minutes=1440,
    span_minutes=1440,
)
COMPUTED_AT = datetime(2026, 11, 22, 0, 15, tzinfo=MOSCOW)
FIRST_SAMPLE = datetime(2026, 11, 19, 12, 0, tzinfo=MOSCOW)
EVENING = datetime(2026, 11, 20, 23, 59, tzinfo=MOSCOW)
NOW = datetime(2026, 11, 22, 7, 0, tzinfo=MOSCOW)
POINT_ONE = MinuteSample(phases={'l1': Decimal(25)})


def _day(day: date, *, basis: str | None = None, closed: bool = True) -> EnergyDayRecord:
    return EnergyDayRecord(
        day=day,
        tally=STORED,
        basis=BASIS.day_key(day) if basis is None else basis,
        closed=closed,
        computed_at=COMPUTED_AT,
    )


def _ledger(records: dict[date, EnergyDayRecord]) -> tuple[EnergyLedger, EnergySampleSourceStub]:
    samples = EnergySampleSourceStub(
        samples={
            FIRST_SAMPLE: POINT_ONE,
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
    return ledgers.open(date(2026, 1, 1), date(2026, 11, 22)), samples


@pytest.fixture
def f_settled() -> tuple[EnergyLedger, EnergySampleSourceStub]:
    return _ledger({date(2026, 11, 21): _day(date(2026, 11, 21))})


@pytest.fixture
def f_stale() -> tuple[EnergyLedger, EnergySampleSourceStub]:
    return _ledger(
        {
            date(2026, 11, 20): _day(date(2026, 11, 20), closed=False),
            date(2026, 11, 21): _day(date(2026, 11, 21), basis='older'),
        },
    )


def test_ledger_takes_a_closed_day_from_its_row_and_counts_only_the_partial_days_from_the_samples(
    f_settled: tuple[EnergyLedger, EnergySampleSourceStub],
) -> None:
    ledger, samples = f_settled

    tally = ledger.between(EVENING, NOW)

    hourly = list(NO_HOURS)
    hourly[6], hourly[23] = Decimal('0.1'), Decimal('0.1')
    assert (tally, samples.reads, ledger.pending) == (
        EnergyTally(
            amount=EnergyAmount(t1_kwh=Decimal('10.1'), t2_kwh=Decimal('30.1'), cost=Decimal('251.50')),
            covered_minutes=1442,
            span_minutes=1441 + 7 * 60,
            hourly=tuple(hourly),
        ),
        [(EVENING, datetime(2026, 11, 21, tzinfo=MOSCOW)), (datetime(2026, 11, 22, tzinfo=MOSCOW), NOW)],
        frozenset(),
    )


def test_ledger_reads_no_samples_for_a_whole_day_still_to_be_rolled_up_and_names_it_pending(
    f_stale: tuple[EnergyLedger, EnergySampleSourceStub],
) -> None:
    ledger, samples = f_stale

    tally = ledger.between(datetime(2026, 11, 20, tzinfo=MOSCOW), datetime(2026, 11, 22, tzinfo=MOSCOW))

    assert (tally.amount.total_kwh, tally.covered_minutes, tally.span_minutes, samples.reads, ledger.pending) == (
        Decimal(0),
        0,
        2 * 1440,
        [],
        frozenset({date(2026, 11, 20), date(2026, 11, 21)}),
    )


def test_ledger_counts_the_span_before_the_first_sample_as_uncovered_in_one_step(
    f_settled: tuple[EnergyLedger, EnergySampleSourceStub],
) -> None:
    ledger, samples = f_settled

    tally = ledger.between(datetime(2020, 1, 1, tzinfo=MOSCOW), datetime(2026, 11, 19, tzinfo=MOSCOW))

    assert (tally.covered_minutes, tally.span_minutes, samples.reads, ledger.pending) == (
        0,
        int((datetime(2026, 11, 19, tzinfo=MOSCOW) - datetime(2020, 1, 1, tzinfo=MOSCOW)) / timedelta(minutes=1)),
        [],
        frozenset(),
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
