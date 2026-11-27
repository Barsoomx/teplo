from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.tariffs.domain.energy import ZERO
from apps.tariffs.domain.meter import KWH_MAX, NOTE_MAX_LENGTH

KWH_VALIDATORS = [MinValueValidator(ZERO), MaxValueValidator(KWH_MAX)]


class MeterReading(models.Model):
    taken_at = models.DateTimeField(unique=True)
    t1_kwh = models.DecimalField(max_digits=10, decimal_places=3, validators=KWH_VALIDATORS)
    t2_kwh = models.DecimalField(max_digits=10, decimal_places=3, validators=KWH_VALIDATORS)
    note = models.CharField(max_length=NOTE_MAX_LENGTH, blank=True)

    class Meta:
        ordering = ('-taken_at',)

    def __str__(self) -> str:
        return f'{self.taken_at:%Y-%m-%d %H:%M} T1 {self.t1_kwh} T2 {self.t2_kwh}'
