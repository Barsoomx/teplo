from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.tariff import PeakInterval, PeakSpan, Register, TariffBook, TariffSchedule, TariffSegment

MOSCOW = ZoneInfo('Europe/Moscow')
T1_PRICE = Decimal('10.11')
T2_PRICE = Decimal('4.61')
DAY_NIGHT = TariffSchedule(
    name='День 7–23',
    valid_from=datetime(2022, 11, 14, tzinfo=MOSCOW),
    t1_price=T1_PRICE,
    t2_price=T2_PRICE,
    peaks=(PeakInterval(start=time(7), end=time(23)),),
)
MORNING_PEAK = TariffSchedule(
    name='Т1 6–10',
    valid_from=datetime(2026, 11, 27, tzinfo=MOSCOW),
    t1_price=T1_PRICE,
    t2_price=T2_PRICE,
    peaks=(PeakInterval(start=time(6), end=time(10)),),
)
LATE_EVENING = TariffSchedule(
    name='Т1 22–02',
    valid_from=datetime(2026, 12, 1, tzinfo=MOSCOW),
    t1_price=Decimal('12.00'),
    t2_price=T2_PRICE,
    peaks=(PeakInterval(start=time(22), end=time(0)), PeakInterval(start=time(0), end=time(2))),
)
BOOK = TariffBook(schedules=(MORNING_PEAK, DAY_NIGHT), zone=MOSCOW)


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=MOSCOW)


@pytest.mark.parametrize(
    ('moment', 'register'),
    [
        (_at(20, 8), Register.T1),
        (_at(20, 23), Register.T2),
        (_at(20, 6, 30), Register.T2),
        (_at(28, 6), Register.T1),
        (_at(28, 9, 59), Register.T1),
        (_at(28, 10), Register.T2),
        (_at(28, 12), Register.T2),
        (datetime(2022, 11, 13, 12, 0, tzinfo=MOSCOW), None),
    ],
    ids=[
        'day_zone_of_the_old_schedule',
        'night_zone_of_the_old_schedule',
        'early_morning_of_the_old_schedule',
        'peak_starts',
        'last_minute_of_the_peak',
        'peak_ends',
        'midday_of_the_new_schedule',
        'before_any_schedule',
    ],
)
def test_register_follows_the_newest_schedule_in_force(moment: datetime, register: Register | None) -> None:
    assert BOOK.register_at(moment) is register


def test_segments_split_a_range_by_register_and_the_schedule_in_force() -> None:
    assert BOOK.segments(_at(26, 22), _at(27, 12)) == (
        TariffSegment(start=_at(26, 22), end=_at(26, 23), register=Register.T1, price=T1_PRICE),
        TariffSegment(start=_at(26, 23), end=_at(27, 6), register=Register.T2, price=T2_PRICE),
        TariffSegment(start=_at(27, 6), end=_at(27, 10), register=Register.T1, price=T1_PRICE),
        TariffSegment(start=_at(27, 10), end=_at(27, 12), register=Register.T2, price=T2_PRICE),
    )


def test_segments_before_any_schedule_count_as_t2_without_a_price() -> None:
    first = DAY_NIGHT.valid_from

    assert BOOK.segments(datetime(2022, 11, 13, 23, 0, tzinfo=MOSCOW), first.replace(hour=1)) == (
        TariffSegment(start=datetime(2022, 11, 13, 23, 0, tzinfo=MOSCOW), end=first, register=Register.T2, price=None),
        TariffSegment(start=first, end=first.replace(hour=1), register=Register.T2, price=T2_PRICE),
    )


@pytest.mark.parametrize(
    ('book', 'moment', 'until'),
    [
        (BOOK, _at(28, 7), _at(28, 10)),
        (BOOK, _at(28, 11), None),
        (BOOK, _at(26, 21), _at(26, 23)),
        (TariffBook(schedules=(LATE_EVENING,), zone=MOSCOW), datetime(2026, 11, 30, 23, 0, tzinfo=MOSCOW), None),
        (
            TariffBook(schedules=(MORNING_PEAK, LATE_EVENING), zone=MOSCOW),
            datetime(2026, 12, 2, 23, 0, tzinfo=MOSCOW),
            datetime(2026, 12, 3, 2, 0, tzinfo=MOSCOW),
        ),
    ],
    ids=[
        'peak_ends_at_ten',
        'no_peak_outside_t1',
        'day_zone_of_the_schedule_in_force_then',
        'before_its_schedule',
        'two_rows_across_midnight_make_one_peak',
    ],
)
def test_peak_lasts_until_the_register_leaves_t1(book: TariffBook, moment: datetime, until: datetime | None) -> None:
    assert book.peak_until(moment) == until


WHOLE_DAY = TariffSchedule(
    name='Т1 весь день',
    valid_from=datetime(2026, 11, 1, tzinfo=MOSCOW),
    t1_price=T1_PRICE,
    t2_price=T2_PRICE,
    peaks=(PeakInterval(start=time(0), end=time(0)),),
)


@pytest.mark.parametrize(
    ('book', 'moment', 'span'),
    [
        (BOOK, _at(28, 7), PeakSpan(until=_at(28, 10))),
        (BOOK, _at(28, 11), None),
        (TariffBook(schedules=(WHOLE_DAY,), zone=MOSCOW), _at(28, 7), PeakSpan(until=None)),
        (TariffBook(schedules=(WHOLE_DAY,), zone=MOSCOW), _at(28, 7, 1), PeakSpan(until=None)),
    ],
    ids=['peak_with_an_end', 'outside_t1', 'whole_day_t1_has_no_end', 'and_stays_the_same_a_minute_later'],
)
def test_peak_span_ends_where_t1_ends_and_reads_the_same_while_t1_never_ends(
    book: TariffBook,
    moment: datetime,
    span: PeakSpan | None,
) -> None:
    assert book.peak_at(moment) == span


def test_schedules_between_two_moments_are_the_one_in_force_and_those_that_start_within() -> None:
    assert BOOK.schedules_between(_at(26, 0), _at(28, 0)) == (DAY_NIGHT, MORNING_PEAK)
