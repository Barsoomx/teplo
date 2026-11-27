from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.core.domain.events import DomainEvent, EventDispatcher
from apps.tariffs.domain.basis import EnergyBasis
from apps.tariffs.domain.energy import NO_HOURS, EnergyAmount, EnergyTally, MinuteSample, PhasePlan
from apps.tariffs.domain.events import EnergyReported
from apps.tariffs.domain.meter import EnergyForecast, ForecastBasis, MeterReadingRecord
from apps.tariffs.domain.ports import EnergyDayRecord
from apps.tariffs.domain.report import EnergyReport, ReportSchedule
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule
from apps.tariffs.services.energy_ledger import EnergyLedgers
from apps.tariffs.stubs import (
    EnergyDayStoreStub,
    EnergyReportStoreStub,
    EnergySampleSourceStub,
    MeterReadingStoreStub,
    PhasePlanSourceStub,
    TariffStoreStub,
)
from apps.tariffs.usecases.report_energy import ReportEnergyInputDTO, ReportEnergyOutputDTO, ReportEnergyUseCase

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
            valid_from=datetime(2026, 10, 1, tzinfo=MOSCOW),
            t1_price=Decimal('10.00'),
            t2_price=Decimal('5.00'),
            peaks=(PeakInterval(start=time(6), end=time(10)),),
        ),
    ),
    zone=MOSCOW,
)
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
    note='',
)
NOW = datetime(2026, 11, 21, 10, 5, tzinfo=MOSCOW)
TODAY = date(2026, 11, 21)
YESTERDAY = date(2026, 11, 20)
POINT_ONE = MinuteSample(phases={'l1': Decimal(25)})
SAMPLES = {
    datetime(2026, 11, 17, 18, 0, tzinfo=MOSCOW): POINT_ONE,
    datetime(2026, 11, 19, 7, 0, tzinfo=MOSCOW): POINT_ONE,
    datetime(2026, 11, 20, 12, 0, tzinfo=MOSCOW): POINT_ONE,
}
LIVE = ReportSchedule(live=True, report_at=time(10, 5), reported_on=YESTERDAY)


def _hours(hour: int) -> tuple[Decimal, ...]:
    return (*NO_HOURS[:hour], Decimal('0.1'), *NO_HOURS[hour + 1 :])


def _record(day: date, tally: EnergyTally) -> EnergyDayRecord:
    return EnergyDayRecord(day=day, tally=tally, basis=BASIS.day_key(day), closed=True, computed_at=NOW)


ROWS = {
    date(2026, 11, 19): _record(
        date(2026, 11, 19),
        EnergyTally(
            amount=EnergyAmount(t1_kwh=Decimal('0.1'), t2_kwh=Decimal(0), cost=Decimal('1.0')),
            covered_minutes=1440,
            span_minutes=1440,
            hourly=_hours(7),
        ),
    ),
    YESTERDAY: _record(
        YESTERDAY,
        EnergyTally(
            amount=EnergyAmount(t1_kwh=Decimal(0), t2_kwh=Decimal('0.1'), cost=Decimal('0.5')),
            covered_minutes=1440,
            span_minutes=1440,
            hourly=_hours(12),
        ),
    ),
}
DARK_DAY = _record(
    YESTERDAY,
    EnergyTally(
        amount=EnergyAmount(t1_kwh=Decimal(0), t2_kwh=Decimal(0), cost=Decimal(0)), covered_minutes=0, span_minutes=1440
    ),
)


def _use_case(
    reports: EnergyReportStoreStub,
    events: list[DomainEvent],
    *,
    rows: dict[date, EnergyDayRecord],
    samples: dict[datetime, MinuteSample] = SAMPLES,
    readings: tuple[MeterReadingRecord, ...] = (LAST, PREVIOUS),
) -> ReportEnergyUseCase:
    dispatcher = EventDispatcher()
    dispatcher.register(EnergyReported, events.append)
    return ReportEnergyUseCase(
        reports=reports,
        readings=MeterReadingStoreStub(readings=list(readings)),
        ledgers=EnergyLedgers(
            tariffs=TariffStoreStub(book=BOOK),
            plans=PhasePlanSourceStub(plan=PLAN),
            samples=EnergySampleSourceStub(samples=samples),
            days=EnergyDayStoreStub(records=dict(rows)),
        ),
        dispatcher=dispatcher,
    )


@pytest.fixture
def f_reports() -> EnergyReportStoreStub:
    return EnergyReportStoreStub(schedule=LIVE)


@pytest.fixture
def f_events() -> list[DomainEvent]:
    return []


@pytest.fixture
def f_use_case(f_reports: EnergyReportStoreStub, f_events: list[DomainEvent]) -> ReportEnergyUseCase:
    return _use_case(f_reports, f_events, rows=ROWS)


@pytest.fixture
def f_unread_use_case(f_reports: EnergyReportStoreStub, f_events: list[DomainEvent]) -> ReportEnergyUseCase:
    return _use_case(f_reports, f_events, rows=ROWS, readings=())


@pytest.fixture
def f_unrolled_use_case(f_reports: EnergyReportStoreStub, f_events: list[DomainEvent]) -> ReportEnergyUseCase:
    return _use_case(f_reports, f_events, rows={date(2026, 11, 19): ROWS[date(2026, 11, 19)]})


@pytest.fixture(
    params=[{'samples': {}, 'rows': {}}, {'samples': SAMPLES, 'rows': {**ROWS, YESTERDAY: DARK_DAY}}],
    ids=['before_the_first_sample', 'yesterday_unseen'],
)
def f_dark_use_case(
    request: pytest.FixtureRequest,
    f_reports: EnergyReportStoreStub,
    f_events: list[DomainEvent],
) -> ReportEnergyUseCase:
    return _use_case(f_reports, f_events, samples=request.param['samples'], rows=request.param['rows'])


@pytest.fixture(
    params=[
        (LIVE, NOW - timedelta(minutes=1), True),
        (replace(LIVE, reported_on=TODAY), NOW, True),
        (replace(LIVE, live=False), NOW, True),
        (LIVE, NOW, False),
    ],
    ids=['before_its_time', 'sent_today', 'switched_off', 'clock_untrusted'],
)
def f_idle(
    request: pytest.FixtureRequest,
    f_events: list[DomainEvent],
) -> tuple[ReportEnergyUseCase, EnergyReportStoreStub, ReportEnergyInputDTO]:
    schedule, now, trusted = request.param
    reports = EnergyReportStoreStub(schedule=schedule)
    return _use_case(reports, f_events, rows=ROWS), reports, ReportEnergyInputDTO(now=now, clock_trusted=trusted)


def test_report_sends_yesterday_corrected_with_the_month_so_far_and_its_forecast(
    f_use_case: ReportEnergyUseCase,
    f_reports: EnergyReportStoreStub,
    f_events: list[DomainEvent],
) -> None:
    output = f_use_case.execute(ReportEnergyInputDTO(now=NOW, clock_trusted=True))

    report = EnergyReport(
        day=YESTERDAY,
        amount=EnergyAmount(t1_kwh=Decimal('0.000'), t2_kwh=Decimal('0.122'), cost=Decimal('0.61')),
        corrected=True,
        coverage=Decimal('1.0000'),
        since=LAST.taken_at,
        since_cost=Decimal('1.83'),
        forecast=EnergyForecast(
            amount=EnergyAmount(t1_kwh=Decimal('1.769'), t2_kwh=Decimal('1.830'), cost=Decimal('26.84')),
            period_end=LAST.taken_at + timedelta(days=30),
            basis=ForecastBasis.LAST_7_DAYS,
        ),
    )
    assert (output, f_events, f_reports.marked) == (
        ReportEnergyOutputDTO(report=report),
        [EnergyReported(report=report, occurred_at=NOW)],
        [TODAY],
    )


def test_report_before_the_first_readings_sends_teplo_s_own_count_of_yesterday(
    f_unread_use_case: ReportEnergyUseCase,
) -> None:
    output = f_unread_use_case.execute(ReportEnergyInputDTO(now=NOW, clock_trusted=True))

    assert output == ReportEnergyOutputDTO(
        report=EnergyReport(
            day=YESTERDAY,
            amount=EnergyAmount(t1_kwh=Decimal('0.000'), t2_kwh=Decimal('0.100'), cost=Decimal('0.50')),
            corrected=False,
            coverage=Decimal('1.0000'),
            since=None,
            since_cost=None,
            forecast=None,
        ),
    )


def test_report_does_nothing_off_its_time_or_without_a_trusted_clock(
    f_idle: tuple[ReportEnergyUseCase, EnergyReportStoreStub, ReportEnergyInputDTO],
    f_events: list[DomainEvent],
) -> None:
    use_case, reports, input_dto = f_idle

    output = use_case.execute(input_dto)

    assert (output, f_events, reports.marked) == (ReportEnergyOutputDTO(report=None), [], [])


def test_report_waits_until_yesterday_is_rolled_up(
    f_unrolled_use_case: ReportEnergyUseCase,
    f_reports: EnergyReportStoreStub,
    f_events: list[DomainEvent],
) -> None:
    output = f_unrolled_use_case.execute(ReportEnergyInputDTO(now=NOW, clock_trusted=True))

    assert (output, f_events, f_reports.marked) == (ReportEnergyOutputDTO(report=None), [], [])


def test_report_without_data_for_yesterday_sends_nothing_and_waits_for_the_next_day(
    f_dark_use_case: ReportEnergyUseCase,
    f_reports: EnergyReportStoreStub,
    f_events: list[DomainEvent],
) -> None:
    output = f_dark_use_case.execute(ReportEnergyInputDTO(now=NOW, clock_trusted=True))

    assert (output, f_events, f_reports.marked) == (ReportEnergyOutputDTO(report=None), [], [TODAY])
