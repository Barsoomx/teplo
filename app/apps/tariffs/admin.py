from decimal import Decimal
from typing import Any

from django import forms
from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils import timezone
from django.utils.translation import gettext_lazy

from apps.core.domain.errors import SettingsRejectedError
from apps.tariffs.domain.meter import reading_problems
from apps.tariffs.domain.tariff import PeakInterval
from apps.tariffs.domain.tariff_config import ends_after_start, peak_problems
from apps.tariffs.models import EnergyDay, EnergyReportSettings, MeterReading, TariffPeak, TariffSchedule
from apps.tariffs.repositories.meter_reading import MeterReadingRepository
from apps.tariffs.usecases.delete_meter_reading import DeleteMeterReadingInputDTO, DeleteMeterReadingUseCase
from apps.tariffs.usecases.record_meter_reading import (
    RecordMeterReadingInputDTO,
    RecordMeterReadingUseCase,
    meter_reading_draft,
)

PEAKS_OVERLAP = gettext_lazy('The T1 intervals of a schedule must not overlap')
READING_PROBLEMS = {
    'in_future': gettext_lazy('The readings cannot be taken later than the current minute'),
    'reading_taken': gettext_lazy('Readings of this moment are already entered'),
    'below_previous_reading': gettext_lazy('Below the readings before it: the meter only counts up'),
    'above_next_reading': gettext_lazy('Above the readings after it: the meter only counts up'),
}
READING_REFUSED = gettext_lazy('Not saved: %(problems)s')
UNKNOWN_READING_PROBLEM = gettext_lazy('Not saved: check the values')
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


class MeterReadingAdminForm(forms.ModelForm):
    class Meta:
        model = MeterReading
        fields = ('taken_at', 't1_kwh', 't2_kwh', 'note')

    def clean(self) -> dict[str, Any]:
        super().clean()
        data = self.cleaned_data
        if any(data.get(field) is None for field in ('taken_at', 't1_kwh', 't2_kwh')):
            return data

        draft = meter_reading_draft(data['taken_at'], data['t1_kwh'], data['t2_kwh'], data.get('note') or '')
        others = [reading for reading in MeterReadingRepository.readings() if reading.id != self.instance.pk]
        for problem in reading_problems(draft, others, timezone.now()):
            self.add_error(
                problem.field if problem.field in self.fields else None,
                str(READING_PROBLEMS.get(problem.code, UNKNOWN_READING_PROBLEM)),
            )
        return data


@admin.register(MeterReading)
class MeterReadingAdmin(admin.ModelAdmin):
    form = MeterReadingAdminForm
    list_display = ('taken_at', 't1_kwh', 't2_kwh', 'note')

    def save_model(self, request: HttpRequest, obj: MeterReading, form: forms.ModelForm, change: bool) -> None:  # noqa: ARG002
        try:
            output = RecordMeterReadingUseCase.init().execute(
                RecordMeterReadingInputDTO(
                    taken_at=obj.taken_at,
                    t1_kwh=obj.t1_kwh,
                    t2_kwh=obj.t2_kwh,
                    note=obj.note,
                    now=timezone.now(),
                    reading_id=obj.pk if change else None,
                ),
            )
        except SettingsRejectedError as error:
            codes = ', '.join(str(READING_PROBLEMS.get(problem.code, problem.code)) for problem in error.problems)
            self.message_user(request, str(READING_REFUSED) % {'problems': codes}, messages.ERROR)
            return

        obj.pk = output.reading.id

    def delete_model(self, request: HttpRequest, obj: MeterReading) -> None:  # noqa: ARG002
        DeleteMeterReadingUseCase.init().execute(DeleteMeterReadingInputDTO(reading_id=obj.pk, now=timezone.now()))

    def delete_queryset(self, request: HttpRequest, queryset: QuerySet[MeterReading]) -> None:  # noqa: ARG002
        use_case = DeleteMeterReadingUseCase.init()
        for reading_id in queryset.values_list('pk', flat=True):
            use_case.execute(DeleteMeterReadingInputDTO(reading_id=reading_id, now=timezone.now()))


@admin.register(EnergyReportSettings)
class EnergyReportSettingsAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'daily_report_live', 'report_at', 'last_reported_on')
    readonly_fields = ('last_reported_on',)

    def has_add_permission(self, request: HttpRequest) -> bool:  # noqa: ARG002
        return not EnergyReportSettings.objects.exists()

    def has_delete_permission(self, request: HttpRequest, obj: EnergyReportSettings | None = None) -> bool:  # noqa: ARG002
        return False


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
