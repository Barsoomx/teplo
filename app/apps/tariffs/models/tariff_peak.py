from datetime import time

from django.db import models
from django.utils.translation import gettext_lazy

PEAK_END_HELP = gettext_lazy('After the start; 00:00 means midnight. An interval across midnight is two rows')
PEAK_NOT_AFTER_START = gettext_lazy('The interval must end after it starts; 00:00 as the end means midnight')


class TariffPeak(models.Model):
    schedule = models.ForeignKey('tariffs.TariffSchedule', on_delete=models.CASCADE, related_name='peaks')
    start = models.TimeField()
    end = models.TimeField(help_text=PEAK_END_HELP)

    class Meta:
        ordering = ('start',)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end__gt=models.F('start')) | models.Q(end=time(0)),
                name='tariff_peak_ends_after_its_start',
                violation_error_message=PEAK_NOT_AFTER_START,
            ),
        ]

    def __str__(self) -> str:
        return f'{self.start:%H:%M}–{self.end:%H:%M}'
