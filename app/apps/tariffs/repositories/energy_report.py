from datetime import date

from apps.tariffs.domain.report import ReportSchedule
from apps.tariffs.models import EnergyReportSettings


class EnergyReportRepository:
    @staticmethod
    def schedule() -> ReportSchedule:
        stored = EnergyReportSettings.objects.order_by('pk').first()
        report_settings = EnergyReportSettings() if stored is None else stored
        return ReportSchedule(
            live=report_settings.daily_report_live,
            report_at=report_settings.report_at,
            reported_on=report_settings.last_reported_on,
        )

    @staticmethod
    def mark_reported(on: date) -> None:
        stored = EnergyReportSettings.objects.order_by('pk').first()
        if stored is None:
            EnergyReportSettings.objects.create(last_reported_on=on)
            return

        EnergyReportSettings.objects.filter(pk=stored.pk).update(last_reported_on=on)
