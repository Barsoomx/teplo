from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.basis import EnergyBasis
from apps.tariffs.domain.energy import EnergyAmount, EnergyTally, MinuteSample, PhasePlan
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule
from apps.tariffs.services.energy_ledger import EnergyLedgers
from apps.tariffs.stubs import EnergyDayStoreStub, EnergySampleSourceStub, PhasePlanSourceStub, TariffStoreStub
from apps.tariffs.usecases.roll_up_energy import RollUpEnergyInputDTO, RollUpEnergyOutputDTO, RollUpEnergyUseCase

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
FIRST_SAMPLE = datetime(2026, 11, 2, 12, 0, tzinfo=MOSCOW)
NOW = datetime(2026, 11, 9, 7, 0, tzinfo=MOSCOW)
JUST_AFTER_MIDNIGHT = datetime(2026, 11, 3, 0, 5, tzinfo=MOSCOW)
POINT_ONE = MinuteSample(phases={'l1': Decimal(25)})
DAY_SAMPLES = {FIRST_SAMPLE + timedelta(days=offset): POINT_ONE for offset in range(7)}


def _tally(t1: str, t2: str, cost: str, covered: int, span: int) -> EnergyTally:
    return EnergyTally(
        amount=EnergyAmount(t1_kwh=Decimal(t1), t2_kwh=Decimal(t2), cost=Decimal(cost)),
        covered_minutes=covered,
        span_minutes=span,
    )


def _use_case(samples: EnergySampleSourceStub, days: EnergyDayStoreStub) -> RollUpEnergyUseCase:
    plans = PhasePlanSourceStub(plan=PLAN)
    return RollUpEnergyUseCase(
        ledgers=EnergyLedgers(tariffs=TariffStoreStub(book=BOOK), plans=plans, samples=samples, days=days),
        plans=plans,
        samples=samples,
        days=days,
    )


@pytest.fixture
def f_days() -> EnergyDayStoreStub:
    closed = _tally('0', '0.1', '0.5', 1, 1440)
    return EnergyDayStoreStub(
        records={
            date(2026, 11, 3): EnergyDayRecord(
                day=date(2026, 11, 3),
                tally=closed,
                basis=KEY,
                closed=True,
                computed_at=NOW,
            ),
        },
    )


@pytest.fixture
def f_use_case(f_days: EnergyDayStoreStub) -> RollUpEnergyUseCase:
    return _use_case(EnergySampleSourceStub(samples=DAY_SAMPLES), f_days)


@pytest.fixture
def f_empty_use_case(f_days: EnergyDayStoreStub) -> RollUpEnergyUseCase:
    return _use_case(EnergySampleSourceStub(samples={}), f_days)


def test_roll_up_closes_a_few_past_days_a_run_and_stores_today_so_far(
    f_use_case: RollUpEnergyUseCase,
    f_days: EnergyDayStoreStub,
) -> None:
    output = f_use_case.execute(RollUpEnergyInputDTO(now=NOW))

    day = _tally('0', '0.1', '0.5', 1, 1440)
    assert (output, f_days.saved) == (
        RollUpEnergyOutputDTO(
            closed=(date(2026, 11, 2), date(2026, 11, 4), date(2026, 11, 5), date(2026, 11, 6)),
            today=date(2026, 11, 9),
        ),
        [
            EnergyDayRecord(day=date(2026, 11, 2), tally=day, basis=KEY, closed=True, computed_at=NOW),
            EnergyDayRecord(day=date(2026, 11, 4), tally=day, basis=KEY, closed=True, computed_at=NOW),
            EnergyDayRecord(day=date(2026, 11, 5), tally=day, basis=KEY, closed=True, computed_at=NOW),
            EnergyDayRecord(day=date(2026, 11, 6), tally=day, basis=KEY, closed=True, computed_at=NOW),
            EnergyDayRecord(
                day=date(2026, 11, 9),
                tally=_tally('0', '0', '0', 0, 7 * 60),
                basis=KEY,
                closed=False,
                computed_at=NOW,
            ),
        ],
    )


def test_roll_up_closes_yesterday_only_once_its_last_samples_are_flushed(
    f_use_case: RollUpEnergyUseCase,
    f_days: EnergyDayStoreStub,
) -> None:
    output = f_use_case.execute(RollUpEnergyInputDTO(now=JUST_AFTER_MIDNIGHT))

    assert (output.closed, [(record.day, record.closed) for record in f_days.saved]) == (
        (),
        [(date(2026, 11, 3), False)],
    )


def test_roll_up_without_samples_stores_nothing(
    f_empty_use_case: RollUpEnergyUseCase,
    f_days: EnergyDayStoreStub,
) -> None:
    output = f_empty_use_case.execute(RollUpEnergyInputDTO(now=NOW))

    assert (output, f_days.saved) == (RollUpEnergyOutputDTO(closed=(), today=None), [])
