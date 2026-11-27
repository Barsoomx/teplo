from datetime import time

from django.db import models
from django.utils.translation import gettext_lazy

END_HELP = gettext_lazy('After the start; 00:00 ends the window at midnight')
END_NOT_AFTER_START = gettext_lazy('The window must end after it starts; 00:00 as the end means midnight')
WEEKDAYS = [
    (0, 'Monday'),
    (1, 'Tuesday'),
    (2, 'Wednesday'),
    (3, 'Thursday'),
    (4, 'Friday'),
    (5, 'Saturday'),
    (6, 'Sunday'),
]


class ComfortPeriod(models.Model):
    zone = models.ForeignKey(
        'climate.Zone',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='comfort_periods',
    )
    room_climate = models.ForeignKey(
        'climate.RoomClimate',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='comfort_periods',
    )
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS)
    start = models.TimeField()
    end = models.TimeField(help_text=END_HELP)

    class Meta:
        ordering = ('weekday', 'start', 'end')
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end__gt=models.F('start')) | models.Q(end=time(0)),
                name='comfort_period_end_after_start',
                violation_error_message=END_NOT_AFTER_START,
            ),
            models.CheckConstraint(
                condition=models.Q(zone__isnull=False) | models.Q(room_climate__isnull=False),
                name='comfort_period_has_an_owner',
            ),
        ]

    def __str__(self) -> str:
        end = '24:00' if self.end == time(0) else f'{self.end:%H:%M}'
        return f'{self.get_weekday_display()} {self.start:%H:%M}-{end}'
