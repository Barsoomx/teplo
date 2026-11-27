from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.energy import EnergyAmount, EnergyTally, MinuteSample, PhasePlan
from apps.tariffs.domain.meter import Calibration, EnergyForecast, ForecastBasis, MeterReadingRecord, MeterValues
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.domain.tariff import PeakInterval, Register, TariffBook, TariffSchedule
from apps.tariffs.services.energy_ledger import EnergyLedgers
from apps.tariffs.stubs import (
    EnergyDayStoreStub,
    EnergySampleSourceStub,
    MeterReadingStoreStub,
    PhasePlanSourceStub,
    TariffStoreStub,
)
from apps.tariffs.usecases.get_energy_summary import (
    EnergyDayRow,
    EnergySince,
    GetEnergySummaryInputDTO,
    GetEnergySummaryOutputDTO,
    GetEnergySummaryUseCase,
)

MOSCOW = ZoneInfo('Europe/Moscow')
PLAN = PhasePlan(clamped=('l1',), estimated=None, base_amps=Decimal(0), plugs=(), units=(), voltage=Decimal(240))
SCHEDULE = TariffSchedule(
    name='Т1 6–10',
    valid_from=datetime(2026, 10, 1, tzinfo=MOSCOW),
    t1_price=Decimal('10.00'),
    t2_price=Decimal('5.00'),
    peaks=(PeakInterval(start=time(6), end=time(10)),),
)
PREVIOUS = MeterReadingRecord(
    id=1,
    taken_at=datetime(2026, 11, 1, tzinfo=MOSCOW),
    t1_kwh=Decimal('100.000'),
    t2_kwh=Decimal('200.000'),
    note='',
)
LAST = MeterReadingRecord(
    id=2,
    taken_at=datetime(2026, 11, 18, 19, 59, tzinfo=MOSCOW),
    t1_kwh=Decimal('100.022'),
    t2_kwh=Decimal('200.100'),
    note='Нартис-300',
)
NOW = datetime(2026, 11, 21, 19, 59, tzinfo=MOSCOW)
POINT_ONE = MinuteSample(phases={'l1': Decimal(25)})
SAMPLES = {
    datetime(2026, 11, 10, 12, 0, tzinfo=MOSCOW): POINT_ONE,
    datetime(2026, 11, 19, 7, 0, tzinfo=MOSCOW): POINT_ONE,
    datetime(2026, 11, 20, 12, 0, tzinfo=MOSCOW): POINT_ONE,
}
LOGGED = EnergyTally(
    amount=EnergyAmount(t1_kwh=Decimal('3.500'), t2_kwh=Decimal('9.000'), cost=Decimal('80.00')),
    covered_minutes=1296,
    span_minutes=1440,
)


def _use_case(readings: list[MeterReadingRecord]) -> GetEnergySummaryUseCase:
    return GetEnergySummaryUseCase(
        readings=MeterReadingStoreStub(readings=readings),
        ledgers=EnergyLedgers(
            tariffs=TariffStoreStub(book=TariffBook(schedules=(SCHEDULE,), zone=MOSCOW)),
            plans=PhasePlanSourceStub(plan=PLAN),
            samples=EnergySampleSourceStub(samples=SAMPLES),
            days=EnergyDayStoreStub(
                records={
                    date(2026, 11, 20): EnergyDayRecord(
                        day=date(2026, 11, 20),
                        tally=LOGGED,
                        basis='older',
                        closed=True,
                        computed_at=NOW,
                    ),
                },
            ),
        ),
    )


@pytest.fixture
def f_use_case() -> GetEnergySummaryUseCase:
    return _use_case([LAST, PREVIOUS])


@pytest.fixture
def f_first_reading_use_case() -> GetEnergySummaryUseCase:
    return _use_case([LAST])


@pytest.fixture
def f_unread_use_case() -> GetEnergySummaryUseCase:
    return _use_case([])


def test_summary_corrects_the_month_since_the_last_readings_by_the_two_before(
    f_use_case: GetEnergySummaryUseCase,
) -> None:
    output = f_use_case.execute(GetEnergySummaryInputDTO(now=NOW))

    shown = EnergyAmount(t1_kwh=Decimal('0.122'), t2_kwh=Decimal('0.122'), cost=Decimal('1.83'))
    assert output == GetEnergySummaryOutputDTO(
        now=NOW,
        schedule=SCHEDULE,
        register=Register.T2,
        peak_until=None,
        voltage=Decimal(240),
        readings=(LAST, PREVIOUS),
        since=EnergySince(
            reading=LAST,
            seen=EnergyTally(
                amount=EnergyAmount(t1_kwh=Decimal('0.1'), t2_kwh=Decimal('0.1'), cost=Decimal('1.5')),
                covered_minutes=2,
                span_minutes=3 * 1440,
            ),
            shown=shown,
            meter=MeterValues(t1_kwh=Decimal('100.144'), t2_kwh=Decimal('200.222')),
        ),
        calibration=Calibration(
            factor=Decimal('1.22'),
            metered_kwh=Decimal('0.122'),
            seen_kwh=Decimal('0.1'),
            since=PREVIOUS.taken_at,
            until=LAST.taken_at,
        ),
        forecast=EnergyForecast(
            amount=EnergyAmount(t1_kwh=Decimal('1.220'), t2_kwh=Decimal('1.220'), cost=Decimal('18.30')),
            period_end=LAST.taken_at + timedelta(days=30),
            basis=ForecastBasis.SINCE_READING,
        ),
        days=(EnergyDayRow(day=date(2026, 11, 20), amount=LOGGED.amount, coverage=Decimal('0.9000'), closed=True),),
    )


def test_summary_after_the_first_readings_shows_teplo_s_own_count_without_a_correction(
    f_first_reading_use_case: GetEnergySummaryUseCase,
) -> None:
    output = f_first_reading_use_case.execute(GetEnergySummaryInputDTO(now=NOW))

    assert (output.calibration, None if output.since is None else output.since.shown) == (
        None,
        EnergyAmount(t1_kwh=Decimal('0.100'), t2_kwh=Decimal('0.100'), cost=Decimal('1.50')),
    )


def test_summary_without_readings_has_nothing_since(f_unread_use_case: GetEnergySummaryUseCase) -> None:
    output = f_unread_use_case.execute(GetEnergySummaryInputDTO(now=NOW))

    assert (output.since, output.calibration, output.forecast, output.readings) == (None, None, None, ())
