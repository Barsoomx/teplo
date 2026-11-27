from django.db import models


class EnergyDay(models.Model):
    day = models.DateField(unique=True)
    t1_kwh = models.DecimalField(max_digits=10, decimal_places=3)
    t2_kwh = models.DecimalField(max_digits=10, decimal_places=3)
    cost = models.DecimalField(max_digits=10, decimal_places=2)
    covered_minutes = models.PositiveIntegerField()
    span_minutes = models.PositiveIntegerField()
    basis = models.CharField(max_length=16)
    closed = models.BooleanField()
    computed_at = models.DateTimeField()

    class Meta:
        ordering = ('-day',)

    def __str__(self) -> str:
        return f'{self.day:%Y-%m-%d}'
