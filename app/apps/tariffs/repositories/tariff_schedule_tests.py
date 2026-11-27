from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from apps.tariffs.domain.tariff import PeakInterval, TariffSchedule
from apps.tariffs.factories import TariffPeakFactory, TariffScheduleFactory
from apps.tariffs.repositories.tariff_schedule import TariffScheduleRepository

pytestmark = pytest.mark.django_db

MOSCOW = ZoneInfo('Europe/Moscow')
VALID_FROM = datetime(2026, 11, 27, tzinfo=MOSCOW)
SCHEDULE = TariffSchedule(
    name='Т1 6–10',
    valid_from=VALID_FROM,
    t1_price=Decimal('10.11'),
    t2_price=Decimal('4.61'),
    peaks=(PeakInterval(start=time(6), end=time(10)),),
)


@pytest.fixture
def stored_schedule() -> None:
    schedule = TariffScheduleFactory.create(name='Т1 6–10', valid_from=VALID_FROM)
    TariffPeakFactory.create(schedule=schedule, start=time(6), end=time(10))


@pytest.mark.usefixtures('stored_schedule')
def test_book_reads_every_schedule_with_its_t1_intervals_in_the_house_time_zone() -> None:
    book = TariffScheduleRepository.book()

    assert (book.schedules, str(book.zone)) == ((SCHEDULE,), 'Europe/Moscow')


@pytest.mark.usefixtures('stored_schedule')
def test_peak_until_reads_the_end_of_the_peak_from_the_stored_schedules() -> None:
    assert TariffScheduleRepository.peak_until(datetime(2026, 11, 28, 7, 0, tzinfo=MOSCOW)) == datetime(
        2026,
        11,
        28,
        10,
        0,
        tzinfo=MOSCOW,
    )


def test_peak_until_without_a_schedule_is_none() -> None:
    assert TariffScheduleRepository.peak_until(datetime(2026, 11, 28, 7, 0, tzinfo=MOSCOW)) is None
