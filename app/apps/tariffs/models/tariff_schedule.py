from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy

from apps.tariffs.domain.energy import ZERO

PRICE_VALIDATORS = [MinValueValidator(ZERO)]
VALID_FROM_HELP = gettext_lazy(
    'The moment the meter starts counting by this schedule; the newest schedule whose moment has come is in force',
)


class TariffSchedule(models.Model):
    name = models.CharField(max_length=64)
    valid_from = models.DateTimeField(unique=True, help_text=VALID_FROM_HELP)
    t1_price = models.DecimalField(max_digits=8, decimal_places=2, validators=PRICE_VALIDATORS)
    t2_price = models.DecimalField(max_digits=8, decimal_places=2, validators=PRICE_VALIDATORS)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-valid_from',)

    def __str__(self) -> str:
        return self.name
