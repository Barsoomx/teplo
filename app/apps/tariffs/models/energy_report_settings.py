from django.db import models
from django.utils.translation import gettext_lazy

from apps.tariffs.domain.report import REPORT_AT

DAILY_REPORT_HELP = gettext_lazy(
    'While on, teplo sends yesterday’s electricity to Telegram once a day at the time below: kWh by register, '
    'rubles, the sum since the readings and the forecast for the month',
)
REPORT_AT_HELP = gettext_lazy('Local time; the summary goes out on the first run after it')
LAST_REPORTED_HELP = gettext_lazy('The day the last summary went out; teplo sends one a day')


class EnergyReportSettings(models.Model):
    daily_report_live = models.BooleanField(default=False, help_text=DAILY_REPORT_HELP)
    report_at = models.TimeField(default=REPORT_AT, help_text=REPORT_AT_HELP)
    last_reported_on = models.DateField(null=True, blank=True, editable=False, help_text=LAST_REPORTED_HELP)

    class Meta:
        verbose_name_plural = 'energy report settings'

    def __str__(self) -> str:
        return 'Electricity report'
