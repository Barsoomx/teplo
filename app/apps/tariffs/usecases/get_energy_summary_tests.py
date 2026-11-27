from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.basis import EnergyBasis
from apps.tariffs.domain.energy import NO_HOURS, EnergyAmount, EnergyTally, MinuteSample, PhasePlan
from apps.tariffs.domain.meter import Calibration, EnergyForecast, ForecastBasis, MeterReadingRecord, MeterValues
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.domain.tariff import PeakInterval, Register, TariffBook, TariffSchedule
from apps.tariffs.services.energy_figures import EnergySince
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
    GetEnergySummaryInputDTO,
    GetEnergySummaryOutputDTO,
    GetEnergySummaryUseCase,
)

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
SCHEDULE = TariffSchedule(
    name='Т1 6–10',
    valid_from=datetime(2026, 10, 1, tzinfo=MOSCOW),
    t1_price=Decimal('10.00'),
    t2_price=Decimal('5.00'),
    peaks=(PeakInterval(start=time(6), end=time(10)),),
)
BOOK = TariffBook(schedules=(SCHEDULE,), zone=MOSCOW)
BASIS = EnergyBasis(book=BOOK, plan=PLAN)
PREVIOUS = MeterReadingRecord(
    id=1,
    taken_at=datetime(2026, 11, 17, 12, 0, tzinfo=MOSCOW),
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
    datetime(2026, 11, 17, 18, 0, tzinfo=MOSCOW): POINT_ONE,
    datetime(2026, 11, 19, 7, 0, tzinfo=MOSCOW): POINT_ONE,
    datetime(2026, 11, 20, 12, 0, tzinfo=MOSCOW): POINT_ONE,
}


def _hours(hour: int) -> tuple[Decimal, ...]:
    return (*NO_HOURS[:hour], Decimal('0.1'), *NO_HOURS[hour + 1 :])


ROWS = {
    date(2026, 11, 19): EnergyTally(
        amount=EnergyAmount(t1_kwh=Decimal('0.1'), t2_kwh=Decimal(0), cost=Decimal('1.0')),
        covered_minutes=1440,
        span_minutes=1440,
        hourly=_hours(7),
    ),
    date(2026, 11, 20): EnergyTally(
        amount=EnergyAmount(t1_kwh=Decimal(0), t2_kwh=Decimal('0.1'), cost=Decimal('0.5')),
        covered_minutes=1440,
        span_minutes=1440,
        hourly=_hours(12),
    ),
}
PARTLY_SEEN_ROWS = {day: replace(tally, covered_minutes=1360) for day, tally in ROWS.items()}


def _use_case(
    readings: list[MeterReadingRecord],
    days: tuple[date, ...],
    rows: dict[date, EnergyTally] = ROWS,
) -> GetEnergySummaryUseCase:
    return GetEnergySummaryUseCase(
        readings=MeterReadingStoreStub(readings=readings),
        ledgers=EnergyLedgers(
            tariffs=TariffStoreStub(book=BOOK),
            plans=PhasePlanSourceStub(plan=PLAN),
            samples=EnergySampleSourceStub(samples=SAMPLES),
            days=EnergyDayStoreStub(
                records={
                    day: EnergyDayRecord(
                        day=day,
                        tally=rows[day],
                        basis=BASIS.day_key(day),
                        closed=True,
                        computed_at=NOW,
                    )
                    for day in days
                },
            ),
        ),
    )


@pytest.fixture
def f_use_case() -> GetEnergySummaryUseCase:
    return _use_case([LAST, PREVIOUS], (date(2026, 11, 19), date(2026, 11, 20)))


@pytest.fixture
def f_partly_seen_use_case() -> GetEnergySummaryUseCase:
    return _use_case([LAST, PREVIOUS], (date(2026, 11, 19), date(2026, 11, 20)), PARTLY_SEEN_ROWS)


@pytest.fixture
def f_pending_use_case() -> GetEnergySummaryUseCase:
    return _use_case([LAST, PREVIOUS], (date(2026, 11, 20),))


@pytest.fixture
def f_first_reading_use_case() -> GetEnergySummaryUseCase:
    return _use_case([LAST], (date(2026, 11, 19), date(2026, 11, 20)))


@pytest.fixture
def f_unread_use_case() -> GetEnergySummaryUseCase:
    return _use_case([], ())


def test_summary_corrects_the_month_since_the_last_readings_and_projects_its_rest_by_the_hours_of_recent_days(
    f_use_case: GetEnergySummaryUseCase,
) -> None:
    output = f_use_case.execute(GetEnergySummaryInputDTO(now=NOW))

    shown = EnergyAmount(t1_kwh=Decimal('0.122'), t2_kwh=Decimal('0.122'), cost=Decimal('1.83'))
    hourly = list(NO_HOURS)
    hourly[7], hourly[12] = Decimal('0.1'), Decimal('0.1')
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
                covered_minutes=2 * 1440,
                span_minutes=3 * 1440,
                hourly=tuple(hourly),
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
            coverage=Decimal('0.0005'),
        ),
        calibration_pending=False,
        forecast=EnergyForecast(
            amount=EnergyAmount(t1_kwh=Decimal('1.769'), t2_kwh=Decimal('1.769'), cost=Decimal('26.54')),
            period_end=LAST.taken_at + timedelta(days=30),
            basis=ForecastBasis.LAST_7_DAYS,
        ),
        days=(
            EnergyDayRow(
                day=date(2026, 11, 20),
                amount=ROWS[date(2026, 11, 20)].amount,
                shown=EnergyAmount(t1_kwh=Decimal('0.000'), t2_kwh=Decimal('0.122'), cost=Decimal('0.61')),
                coverage=Decimal('1.0000'),
                partial_share=Decimal('0.0000'),
                closed=True,
                pending=False,
            ),
            EnergyDayRow(
                day=date(2026, 11, 19),
                amount=ROWS[date(2026, 11, 19)].amount,
                shown=EnergyAmount(t1_kwh=Decimal('0.122'), t2_kwh=Decimal('0.000'), cost=Decimal('1.22')),
                coverage=Decimal('1.0000'),
                partial_share=Decimal('0.0000'),
                closed=True,
                pending=False,
            ),
        ),
        pending_days=(),
    )


def test_summary_projects_the_month_evenly_from_the_reading_when_no_recent_day_was_seen_in_full(
    f_partly_seen_use_case: GetEnergySummaryUseCase,
) -> None:
    output = f_partly_seen_use_case.execute(GetEnergySummaryInputDTO(now=NOW))

    assert (None if output.forecast is None else output.forecast.basis) == ForecastBasis.SINCE_READING


def test_summary_counts_nothing_for_a_day_still_to_be_rolled_up_and_names_it(
    f_pending_use_case: GetEnergySummaryUseCase,
) -> None:
    output = f_pending_use_case.execute(GetEnergySummaryInputDTO(now=NOW))

    assert (
        None if output.since is None else output.since.seen.amount.t1_kwh,
        output.pending_days,
        output.calibration is not None,
    ) == (Decimal(0), (date(2026, 11, 19),), True)


def test_summary_after_the_first_readings_shows_teplo_s_own_count_without_a_correction(
    f_first_reading_use_case: GetEnergySummaryUseCase,
) -> None:
    output = f_first_reading_use_case.execute(GetEnergySummaryInputDTO(now=NOW))

    assert (output.calibration, output.calibration_pending, None if output.since is None else output.since.shown) == (
        None,
        False,
        EnergyAmount(t1_kwh=Decimal('0.100'), t2_kwh=Decimal('0.100'), cost=Decimal('1.50')),
    )


def test_summary_once_the_billing_month_is_over_stops_at_its_end(f_use_case: GetEnergySummaryUseCase) -> None:
    output = f_use_case.execute(GetEnergySummaryInputDTO(now=LAST.taken_at + timedelta(days=31)))

    assert (None if output.forecast is None else (output.forecast.basis, output.forecast.period_end),) == (
        (ForecastBasis.PERIOD_ENDED, LAST.taken_at + timedelta(days=30)),
    )


def test_summary_without_readings_has_nothing_since(f_unread_use_case: GetEnergySummaryUseCase) -> None:
    output = f_unread_use_case.execute(GetEnergySummaryInputDTO(now=NOW))

    assert (output.since, output.calibration, output.forecast, output.readings) == (None, None, None, ())
