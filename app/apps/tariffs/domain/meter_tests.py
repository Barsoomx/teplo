from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from apps.core.domain.settings import SettingProblem
from apps.tariffs.domain.energy import EnergyAmount
from apps.tariffs.domain.meter import (
    Calibration,
    EnergyForecast,
    ForecastBasis,
    MeterReadingDraft,
    MeterReadingRecord,
    MeterValues,
    calibrate,
    forecast,
    forecast_basis,
    meter_now,
    reading_problems,
)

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


def _draft(taken_at: datetime, t1: str, t2: str, note: str = '') -> MeterReadingDraft:
    return MeterReadingDraft(taken_at=taken_at, t1_kwh=Decimal(t1), t2_kwh=Decimal(t2), note=note)


def test_calibration_compares_the_meter_with_teplo_between_the_last_two_readings() -> None:
    seen = EnergyAmount(t1_kwh=Decimal('40'), t2_kwh=Decimal('60'), cost=Decimal('680'))

    calibration = calibrate(PREVIOUS, LAST, seen)

    assert (calibration, None if calibration is None else calibration.seen_share) == (
        Calibration(
            factor=Decimal('1.22'),
            metered_kwh=Decimal('122.000'),
            seen_kwh=Decimal('100'),
            since=PREVIOUS.taken_at,
            until=LAST.taken_at,
        ),
        Decimal('0.82'),
    )


@pytest.mark.parametrize(
    ('previous', 'seen'),
    [(LAST, SINCE), (PREVIOUS, EnergyAmount(t1_kwh=Decimal(0), t2_kwh=Decimal(0), cost=Decimal(0)))],
    ids=['meter_did_not_move', 'teplo_saw_nothing'],
)
def test_no_calibration_without_energy_on_both_sides(previous: MeterReadingRecord, seen: EnergyAmount) -> None:
    assert calibrate(previous, LAST, seen) is None


def test_meter_now_adds_the_energy_since_its_last_reading() -> None:
    assert meter_now(LAST, SINCE) == MeterValues(t1_kwh=Decimal('58206.154'), t2_kwh=Decimal('25105.846'))


@pytest.mark.parametrize(
    ('elapsed', 'basis'),
    [
        (timedelta(hours=12), ForecastBasis.LAST_7_DAYS),
        (timedelta(days=3), ForecastBasis.SINCE_READING),
        (timedelta(days=9), ForecastBasis.LAST_7_DAYS),
    ],
    ids=['less_than_a_day', 'within_a_week', 'longer_than_a_week'],
)
def test_forecast_takes_the_average_since_the_readings_only_within_a_week(
    elapsed: timedelta,
    basis: ForecastBasis,
) -> None:
    assert forecast_basis(elapsed) is basis


@pytest.mark.parametrize(
    ('now', 'factor'),
    [(NOW, Decimal(10)), (TAKEN_AT + timedelta(days=31), Decimal(1))],
    ids=['rest_of_the_month_at_the_average', 'month_over'],
)
def test_forecast_adds_the_rest_of_the_month_at_the_average_rate(now: datetime, factor: Decimal) -> None:
    estimate = forecast(
        LAST,
        now,
        since=SINCE,
        rate_amount=SINCE,
        rate_span=timedelta(days=3),
        basis=ForecastBasis.SINCE_READING,
    )

    assert estimate == EnergyForecast(
        amount=EnergyAmount(t1_kwh=30 * factor, t2_kwh=60 * factor, cost=Decimal('579.9') * factor),
        period_end=TAKEN_AT + timedelta(days=30),
        basis=ForecastBasis.SINCE_READING,
    )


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
            _draft(NOW + timedelta(hours=1), '58300.000', '25100.000'),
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
        'in_the_future',
        'negative',
        'long_note',
    ],
)
def test_readings_only_count_up_and_are_taken_by_now(
    draft: MeterReadingDraft,
    problems: tuple[SettingProblem, ...],
) -> None:
    assert reading_problems(draft, [PREVIOUS, LAST], NOW) == problems
