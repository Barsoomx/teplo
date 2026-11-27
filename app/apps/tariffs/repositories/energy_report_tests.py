from datetime import date, time

import pytest

from apps.tariffs.domain.report import ReportSchedule
from apps.tariffs.factories import EnergyReportSettingsFactory
from apps.tariffs.models import EnergyReportSettings
from apps.tariffs.repositories.energy_report import EnergyReportRepository

pytestmark = pytest.mark.django_db


@pytest.fixture
def report_settings() -> None:
    EnergyReportSettingsFactory.create(report_at=time(9, 30), last_reported_on=date(2026, 11, 26))


@pytest.mark.usefixtures('report_settings')
def test_schedule_reads_the_gate_the_time_and_the_last_day_sent() -> None:
    assert EnergyReportRepository.schedule() == ReportSchedule(
        live=True,
        report_at=time(9, 30),
        reported_on=date(2026, 11, 26),
    )


def test_schedule_without_settings_is_switched_off_at_the_default_time() -> None:
    assert EnergyReportRepository.schedule() == ReportSchedule(live=False, report_at=time(10, 5), reported_on=None)


@pytest.mark.usefixtures('report_settings')
def test_marking_a_day_reported_keeps_the_settings() -> None:
    EnergyReportRepository.mark_reported(date(2026, 11, 27))

    assert list(EnergyReportSettings.objects.values_list('daily_report_live', 'report_at', 'last_reported_on')) == [
        (True, time(9, 30), date(2026, 11, 27)),
    ]


def test_marking_a_day_reported_without_settings_stores_it_switched_off() -> None:
    EnergyReportRepository.mark_reported(date(2026, 11, 27))

    assert list(EnergyReportSettings.objects.values_list('daily_report_live', 'last_reported_on')) == [
        (False, date(2026, 11, 27)),
    ]
