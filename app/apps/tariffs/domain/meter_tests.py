from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.core.domain.settings import SettingProblem
from apps.tariffs.domain.energy import HOURS, NO_ENERGY, EnergyAmount, EnergyTally
from apps.tariffs.domain.meter import (
    Calibration,
    EnergyForecast,
    ForecastBasis,
    MeterReadingDraft,
    MeterReadingRecord,
    MeterValues,
    calibrate,
    flat_profile,
    forecast,
    meter_now,
    project_energy,
    reading_problems,
)
from apps.tariffs.domain.tariff import PeakInterval, TariffBook, TariffSchedule

MOSCOW = ZoneInfo('Europe/Moscow')
TAKEN_AT = datetime(2026, 11, 18, 16, 59, tzinfo=UTC)
PREVIOUS = MeterReadingRecord(
    id=1,
    taken_at=TAKEN_AT - timedelta(days=30),
    t1_kwh=Decimal('58100.000'),
    t2_kwh=Decimal('25000.000'),
    note='',
)
LAST = MeterReadingRecord(
    id=2,
    taken_at=TAKEN_AT,
    t1_kwh=Decimal('58176.154'),
    t2_kwh=Decimal('25045.846'),
    note='Нартис-300',
)
NOW = TAKEN_AT + timedelta(days=3)
SINCE = EnergyAmount(t1_kwh=Decimal('30'), t2_kwh=Decimal('60'), cost=Decimal('579.9'))
DAY_NIGHT = TariffSchedule(
    name='День 7–23',
    valid_from=datetime(2022, 11, 14, tzinfo=MOSCOW),
    t1_price=Decimal('10.00'),
    t2_price=Decimal('5.00'),
    peaks=(PeakInterval(start=time(7), end=time(23)),),
)
MORNING_PEAK = TariffSchedule(
    name='Т1 6–10',
    valid_from=datetime(2026, 11, 27, 19, 22, tzinfo=MOSCOW),
    t1_price=Decimal('10.00'),
    t2_price=Decimal('5.00'),
    peaks=(PeakInterval(start=time(6), end=time(10)),),
)
BOOK = TariffBook(schedules=(DAY_NIGHT, MORNING_PEAK), zone=MOSCOW)
ONE_KWH_AN_HOUR = (Decimal(1),) * HOURS


def _draft(taken_at: datetime, t1: str, t2: str, note: str = '') -> MeterReadingDraft:
    return MeterReadingDraft(taken_at=taken_at, t1_kwh=Decimal(t1), t2_kwh=Decimal(t2), note=note)


def _tally(t1: str, t2: str, covered: int, span: int) -> EnergyTally:
    return EnergyTally(
        amount=EnergyAmount(t1_kwh=Decimal(t1), t2_kwh=Decimal(t2), cost=Decimal(0)),
        covered_minutes=covered,
        span_minutes=span,
    )


@pytest.mark.parametrize(
    ('covered', 'rough'),
    [(1440, False), (1000, True)],
    ids=['teplo_saw_every_minute', 'teplo_missed_minutes'],
)
def test_calibration_compares_the_meter_with_teplo_between_the_last_two_readings(covered: int, rough: bool) -> None:
    calibration = calibrate(PREVIOUS, LAST, _tally('40', '60', covered, 1440))

    assert (calibration, None if calibration is None else (calibration.seen_share, calibration.rough)) == (
        Calibration(
            factor=Decimal('1.22'),
            metered_kwh=Decimal('122.000'),
            seen_kwh=Decimal('100'),
            since=PREVIOUS.taken_at,
            until=LAST.taken_at,
            coverage=Decimal(covered) / 1440 if covered == 1440 else Decimal('0.6944'),
        ),
        (Decimal('0.82'), rough),
    )


@pytest.mark.parametrize(
    ('previous', 'seen'),
    [(LAST, _tally('30', '60', 1440, 1440)), (PREVIOUS, _tally('0', '0', 0, 1440))],
    ids=['meter_did_not_move', 'teplo_saw_nothing'],
)
def test_no_calibration_without_energy_on_both_sides(previous: MeterReadingRecord, seen: EnergyTally) -> None:
    assert calibrate(previous, LAST, seen) is None


def test_meter_now_adds_the_energy_since_its_last_reading() -> None:
    assert meter_now(LAST, SINCE) == MeterValues(t1_kwh=Decimal('58206.154'), t2_kwh=Decimal('25105.846'))


@pytest.mark.parametrize(
    ('start', 'end', 'projected'),
    [
        (
            datetime(2026, 11, 26, 0, 0, tzinfo=MOSCOW),
            datetime(2026, 11, 27, 0, 0, tzinfo=MOSCOW),
            EnergyAmount(t1_kwh=Decimal(16), t2_kwh=Decimal(8), cost=Decimal(200)),
        ),
        (
            datetime(2026, 11, 28, 0, 0, tzinfo=MOSCOW),
            datetime(2026, 11, 29, 0, 0, tzinfo=MOSCOW),
            EnergyAmount(t1_kwh=Decimal(4), t2_kwh=Decimal(20), cost=Decimal(140)),
        ),
        (
            datetime(2026, 11, 28, 9, 30, tzinfo=MOSCOW),
            datetime(2026, 11, 28, 10, 15, tzinfo=MOSCOW),
            EnergyAmount(t1_kwh=Decimal('0.5'), t2_kwh=Decimal('0.25'), cost=Decimal('6.25')),
        ),
    ],
    ids=['day_by_day_and_night', 'day_after_the_change', 'part_of_an_hour'],
)
def test_projection_spreads_the_hourly_demand_over_the_registers_and_prices_in_force(
    start: datetime,
    end: datetime,
    projected: EnergyAmount,
) -> None:
    assert project_energy(BOOK, ONE_KWH_AN_HOUR, start, end) == projected


def test_forecast_adds_the_rest_of_the_billing_month_under_the_tariff_then_in_force() -> None:
    last = MeterReadingRecord(
        id=3,
        taken_at=datetime(2026, 11, 27, 20, 0, tzinfo=MOSCOW),
        t1_kwh=Decimal('58480.135'),
        t2_kwh=Decimal('25316.042'),
        note='',
    )
    now = datetime(2026, 12, 26, 20, 0, tzinfo=MOSCOW)

    estimate = forecast(last, now, so_far=SINCE, profile=ONE_KWH_AN_HOUR, basis=ForecastBasis.LAST_7_DAYS, book=BOOK)

    assert estimate == EnergyForecast(
        amount=SINCE.plus(EnergyAmount(t1_kwh=Decimal(4), t2_kwh=Decimal(20), cost=Decimal(140))),
        period_end=datetime(2026, 12, 27, 20, 0, tzinfo=MOSCOW),
        basis=ForecastBasis.LAST_7_DAYS,
    )


@pytest.mark.parametrize(
    ('span', 'profile'),
    [(timedelta(days=2), (Decimal('1.875'),) * HOURS), (timedelta(hours=12), None)],
    ids=['two_days', 'less_than_a_day'],
)
def test_flat_profile_spreads_the_energy_since_the_readings_evenly_once_a_day_has_passed(
    span: timedelta,
    profile: tuple[Decimal, ...] | None,
) -> None:
    assert flat_profile(SINCE, span) == profile


def test_projection_of_an_empty_span_is_nothing() -> None:
    assert project_energy(BOOK, ONE_KWH_AN_HOUR, NOW, NOW) == NO_ENERGY


@pytest.mark.parametrize(
    ('draft', 'problems'),
    [
        (_draft(NOW, '58300.000', '25100.000'), ()),
        (_draft(TAKEN_AT - timedelta(days=10), '58150.000', '25020.000'), ()),
        (
            _draft(NOW, '58100.000', '25100.000'),
            (SettingProblem(field='t1_kwh', code='below_previous_reading'),),
        ),
        (
            _draft(TAKEN_AT - timedelta(days=10), '58200.000', '25020.000'),
            (SettingProblem(field='t1_kwh', code='above_next_reading'),),
        ),
        (_draft(TAKEN_AT, '58300.000', '25100.000'), (SettingProblem(field='taken_at', code='reading_taken'),)),
        (
            _draft(NOW + timedelta(minutes=1), '58300.000', '25100.000'),
            (SettingProblem(field='taken_at', code='in_future'),),
        ),
        (_draft(NOW, '-1', '25100.000'), (SettingProblem(field='t1_kwh', code='out_of_range'),)),
        (_draft(NOW, '58300.000', '25100.000', 'x' * 201), (SettingProblem(field='note', code='note_too_long'),)),
    ],
    ids=[
        'after_the_last',
        'between_two_readings',
        'below_the_reading_before',
        'above_the_reading_after',
        'same_moment',
        'after_the_current_minute',
        'negative',
        'long_note',
    ],
)
def test_readings_only_count_up_and_are_taken_by_the_current_minute(
    draft: MeterReadingDraft,
    problems: tuple[SettingProblem, ...],
) -> None:
    assert reading_problems(draft, [PREVIOUS, LAST], NOW + timedelta(seconds=40)) == problems
