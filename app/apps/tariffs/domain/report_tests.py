from dataclasses import replace
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.energy import EnergyAmount
from apps.tariffs.domain.report import EnergyReport, ReportSchedule

MOSCOW = ZoneInfo('Europe/Moscow')
SCHEDULE = ReportSchedule(live=True, report_at=time(10, 5), reported_on=date(2026, 11, 26))
REPORT = EnergyReport(
    day=date(2026, 11, 26),
    amount=EnergyAmount(t1_kwh=Decimal('3.1'), t2_kwh=Decimal('45.1'), cost=Decimal('289')),
    corrected=True,
    coverage=Decimal('0.87'),
    since=None,
    since_cost=None,
    forecast=None,
)


@pytest.mark.parametrize(
    ('schedule', 'now', 'expected'),
    [
        (SCHEDULE, datetime(2026, 11, 27, 10, 5, tzinfo=MOSCOW), True),
        (SCHEDULE, datetime(2026, 11, 27, 23, 59, tzinfo=MOSCOW), True),
        (SCHEDULE, datetime(2026, 11, 27, 10, 4, tzinfo=MOSCOW), False),
        (SCHEDULE, datetime(2026, 11, 26, 12, 0, tzinfo=MOSCOW), False),
        (
            ReportSchedule(live=True, report_at=time(10, 5), reported_on=None),
            datetime(2026, 11, 27, 11, 0, tzinfo=MOSCOW),
            True,
        ),
        (
            ReportSchedule(live=False, report_at=time(10, 5), reported_on=None),
            datetime(2026, 11, 27, 11, 0, tzinfo=MOSCOW),
            False,
        ),
    ],
    ids=['at_its_time', 'later_that_day', 'before_its_time', 'sent_that_day', 'never_sent', 'switched_off'],
)
def test_report_is_due_once_a_day_from_its_time_on(schedule: ReportSchedule, now: datetime, expected: bool) -> None:
    assert schedule.due(now) is expected


@pytest.mark.parametrize(
    ('coverage', 'expected'),
    [(Decimal('0.87'), 87), (Decimal('0.996'), None), (Decimal(1), None), (None, None)],
    ids=['part_of_the_day', 'all_but_a_few_minutes', 'whole_day', 'no_span'],
)
def test_report_names_the_share_of_minutes_seen_only_below_a_whole_day(
    coverage: Decimal | None,
    expected: int | None,
) -> None:
    assert replace(REPORT, coverage=coverage).seen_percent == expected
