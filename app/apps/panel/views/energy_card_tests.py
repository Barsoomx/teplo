from collections.abc import Iterator
from dataclasses import replace
from unittest import mock
from unittest.mock import MagicMock

import pytest
from django.test import Client

from apps.tariffs.domain.meter import ForecastBasis
from apps.tariffs.usecases.get_energy_summary import GetEnergySummaryOutputDTO

pytestmark = pytest.mark.django_db


@pytest.fixture
def m_summary_use_case(energy_summary: GetEnergySummaryOutputDTO) -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.energy_card.GetEnergySummaryUseCase') as use_case:
        use_case.init.return_value.execute.return_value = energy_summary
        yield use_case


@pytest.fixture
def m_ended_summary_use_case(energy_summary: GetEnergySummaryOutputDTO) -> Iterator[MagicMock]:
    forecast = energy_summary.forecast
    assert forecast is not None
    with mock.patch('apps.panel.views.energy_card.GetEnergySummaryUseCase') as use_case:
        use_case.init.return_value.execute.return_value = replace(
            energy_summary,
            forecast=replace(forecast, basis=ForecastBasis.PERIOD_ENDED),
        )
        yield use_case


@pytest.fixture
def m_unread_summary_use_case(energy_summary: GetEnergySummaryOutputDTO) -> Iterator[MagicMock]:
    with mock.patch('apps.panel.views.energy_card.GetEnergySummaryUseCase') as use_case:
        use_case.init.return_value.execute.return_value = replace(energy_summary, since=None, forecast=None)
        yield use_case


def test_energy_card_gives_the_month_so_far_and_the_forecast_and_links_the_page(
    f_russian_client: Client,
    m_summary_use_case: MagicMock,
) -> None:
    response = f_russian_client.get('/energy/card/')

    content = response.content.decode()
    assert (
        response.status_code,
        'С 18 ноября: 1\xa0176 ₽ · прогноз на месяц 3\xa0830 ₽' in content,
        'href="/energy/"' in content,
        '<html' in content,
        m_summary_use_case.init.call_count,
    ) == (200, True, True, False, 1)


def test_energy_card_once_the_month_is_over_asks_for_the_readings(
    f_russian_client: Client,
    m_ended_summary_use_case: MagicMock,
) -> None:
    content = f_russian_client.get('/energy/card/').content.decode()

    assert (
        'месяц кончился: передайте показания' in content,
        'прогноз' in content,
        m_ended_summary_use_case.init.call_count,
    ) == (True, False, 1)


def test_energy_card_without_readings_asks_for_them(
    f_russian_client: Client,
    m_unread_summary_use_case: MagicMock,
) -> None:
    response = f_russian_client.get('/energy/card/')

    assert (
        'Введите показания счётчика, чтобы считать месяц' in response.content.decode(),
        m_unread_summary_use_case.init.call_count,
    ) == (True, 1)


def test_energy_card_requires_login(f_anonymous_client: Client) -> None:
    assert f_anonymous_client.get('/energy/card/').status_code == 302
