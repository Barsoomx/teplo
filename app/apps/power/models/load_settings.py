from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy

from apps.power.domain.load_config import (
    AMPS_MAX,
    BASE_AMPS_MIN,
    ESTIMATE_BASE_AMPS,
    NOMINAL_VOLTAGE,
    SECONDS_MAX,
    SECONDS_MIN,
    VOLTAGE_MAX,
    VOLTAGE_MIN,
)
from apps.power.domain.loads import MEASURED_PHASES
from apps.power.models.load import AMPS_VALIDATORS

SECONDS_VALIDATORS = [MinValueValidator(SECONDS_MIN), MaxValueValidator(SECONDS_MAX)]
NOMINAL_VOLTAGE_HELP = gettext_lazy(
    'The voltage the energy meter counts every minute of current at, as the clamps measure current only; '
    'the days it has rolled up are counted again with a new voltage',
)
ESTIMATED_UNTIL_HELP = gettext_lazy(
    'The moment a clamp started measuring the estimated phase, the first minute it reads: from then on load '
    'management and the energy count read the clamp, and the minutes before it keep the estimate, so leave the '
    'estimated phase set',
)
ESTIMATED_PHASE_CHOICES = [('', '—'), *((phase.value, phase.value) for phase in MEASURED_PHASES)]


class LoadSettings(models.Model):
    load_management_live = models.BooleanField(default=False)
    start_ceiling_amps = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=Decimal('20.0'),
        validators=AMPS_VALIDATORS,
    )
    shed_amps = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=Decimal('24.0'),
        validators=AMPS_VALIDATORS,
    )
    shed_hold_seconds = models.PositiveIntegerField(default=3, validators=SECONDS_VALIDATORS)
    restore_amps = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=Decimal('18.0'),
        validators=AMPS_VALIDATORS,
    )
    restore_hold_seconds = models.PositiveIntegerField(default=120, validators=SECONDS_VALIDATORS)
    shed_interval_seconds = models.PositiveIntegerField(default=1, validators=SECONDS_VALIDATORS)
    restore_interval_seconds = models.PositiveIntegerField(default=60, validators=SECONDS_VALIDATORS)
    start_interval_seconds = models.PositiveIntegerField(default=30, validators=SECONDS_VALIDATORS)
    meter_lost_after_seconds = models.PositiveIntegerField(default=60, validators=SECONDS_VALIDATORS)
    default_load_amps = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=Decimal('6.0'),
        validators=AMPS_VALIDATORS,
    )
    estimated_phase = models.CharField(
        max_length=16,
        choices=ESTIMATED_PHASE_CHOICES,
        blank=True,
        default='',
        db_default='',
    )
    estimated_until = models.DateTimeField(
        null=True,
        blank=True,
        default=None,
        db_default=None,
        help_text=ESTIMATED_UNTIL_HELP,
    )
    estimated_base_amps = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=ESTIMATE_BASE_AMPS,
        db_default=ESTIMATE_BASE_AMPS,
        validators=[MinValueValidator(BASE_AMPS_MIN), MaxValueValidator(AMPS_MAX)],
    )
    nominal_voltage = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        default=NOMINAL_VOLTAGE,
        db_default=NOMINAL_VOLTAGE,
        validators=[MinValueValidator(VOLTAGE_MIN), MaxValueValidator(VOLTAGE_MAX)],
        help_text=NOMINAL_VOLTAGE_HELP,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'load settings'
        constraints = [
            models.CheckConstraint(
                condition=models.Q(restore_amps__lte=models.F('start_ceiling_amps')),
                name='load_settings_restore_at_or_below_start_ceiling',
            ),
            models.CheckConstraint(
                condition=models.Q(start_ceiling_amps__lt=models.F('shed_amps')),
                name='load_settings_start_ceiling_below_shed',
            ),
        ]

    def __str__(self) -> str:
        return 'Load settings'
