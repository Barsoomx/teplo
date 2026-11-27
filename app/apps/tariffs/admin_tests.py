from collections.abc import Iterator
from datetime import time

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import translation

from apps.tariffs.models import TariffPeak, TariffSchedule

pytestmark = pytest.mark.django_db

SCHEDULE_POSTED = {
    'name': 'Т1 6–10',
    'valid_from_0': '2026-11-27',
    'valid_from_1': '00:00:00',
    't1_price': '10.11',
    't2_price': '4.61',
    'peaks-TOTAL_FORMS': '2',
    'peaks-INITIAL_FORMS': '0',
    'peaks-MIN_NUM_FORMS': '0',
    'peaks-MAX_NUM_FORMS': '1000',
    'peaks-0-start': '06:00',
    'peaks-0-end': '10:00',
}


@pytest.fixture
def f_admin_client() -> Iterator[Client]:
    client = Client(headers={'accept-language': 'ru'})
    client.force_login(User.objects.create_superuser(username='owner', password='owner-password'))  # noqa: S106
    with translation.override('ru'):
        yield client


def test_admin_stores_a_schedule_with_a_t1_interval_up_to_midnight(f_admin_client: Client) -> None:
    response = f_admin_client.post(
        '/admin/tariffs/tariffschedule/add/',
        {**SCHEDULE_POSTED, 'peaks-1-start': '22:00', 'peaks-1-end': '00:00'},
    )

    assert (response.status_code, sorted(TariffPeak.objects.values_list('start', 'end'))) == (
        302,
        [(time(6), time(10)), (time(22), time(0))],
    )


@pytest.mark.parametrize(
    ('second', 'message'),
    [
        ({'peaks-1-start': '09:00', 'peaks-1-end': '11:00'}, 'Интервалы Т1 одного расписания не должны пересекаться'),
        ({'peaks-1-start': '12:00', 'peaks-1-end': '11:00'}, 'Интервал должен кончаться позже начала'),
    ],
    ids=['overlapping', 'ending_before_its_start'],
)
def test_admin_refuses_t1_intervals_that_overlap_or_end_before_they_start(
    f_admin_client: Client,
    second: dict[str, str],
    message: str,
) -> None:
    response = f_admin_client.post('/admin/tariffs/tariffschedule/add/', {**SCHEDULE_POSTED, **second})

    assert (response.status_code, message in response.content.decode(), TariffSchedule.objects.exists()) == (
        200,
        True,
        False,
    )
