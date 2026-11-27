from decimal import Decimal

from django import forms
from django.contrib import admin
from django.http import HttpRequest
from django.utils.translation import gettext_lazy

from apps.tariffs.domain.tariff import PeakInterval
from apps.tariffs.domain.tariff_config import ends_after_start, peak_problems
from apps.tariffs.models import EnergyDay, MeterReading, TariffPeak, TariffSchedule

PEAKS_OVERLAP = gettext_lazy('The T1 intervals of a schedule must not overlap')
SHARE_PERCENT = Decimal(100)


class TariffPeakFormSet(forms.BaseInlineFormSet):
    def clean(self) -> None:
        super().clean()
        peaks = [peak for peak in (_peak(form) for form in self.forms) if peak is not None and ends_after_start(peak)]
        if peak_problems(peaks):
            raise forms.ValidationError(PEAKS_OVERLAP)


def _peak(form: forms.BaseForm) -> PeakInterval | None:
    data = getattr(form, 'cleaned_data', None) or {}
    if data.get('DELETE') or data.get('start') is None or data.get('end') is None:
        return None

    return PeakInterval(start=data['start'], end=data['end'])


class TariffPeakInline(admin.TabularInline):
    model = TariffPeak
    formset = TariffPeakFormSet
    extra = 0


@admin.register(TariffSchedule)
class TariffScheduleAdmin(admin.ModelAdmin):
    list_display = ('name', 'valid_from', 't1_price', 't2_price', 'peak_hours')
    inlines = (TariffPeakInline,)

    @admin.display(description=gettext_lazy('T1 hours'))
    def peak_hours(self, obj: TariffSchedule) -> str:
        return ', '.join(str(peak) for peak in obj.peaks.all()) or '—'


@admin.register(MeterReading)
class MeterReadingAdmin(admin.ModelAdmin):
    list_display = ('taken_at', 't1_kwh', 't2_kwh', 'note')


@admin.register(EnergyDay)
class EnergyDayAdmin(admin.ModelAdmin):
    list_display = ('day', 't1_kwh', 't2_kwh', 'cost', 'coverage', 'closed', 'computed_at')
    readonly_fields = (
        'day',
        't1_kwh',
        't2_kwh',
        'cost',
        'covered_minutes',
        'span_minutes',
        'basis',
        'closed',
        'computed_at',
    )

    @admin.display(description=gettext_lazy('coverage'))
    def coverage(self, obj: EnergyDay) -> str:
        if obj.span_minutes == 0:
            return '—'

        return f'{Decimal(obj.covered_minutes) * SHARE_PERCENT / Decimal(obj.span_minutes):.0f}%'

    def has_add_permission(self, request: HttpRequest) -> bool:  # noqa: ARG002
        return False
