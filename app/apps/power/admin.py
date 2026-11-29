from typing import Any

from django import forms
from django.contrib import admin
from django.http import HttpRequest
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext_lazy

from apps.power.models import Load, LoadSettings, Outage

SHED_IDENTITY_FIELDS = ('slug', 'kind', 'zone', 'device', 'heat_source')
ESTIMATE_UNTIL = gettext_lazy('%(phase)s: estimate until %(until)s, the clamp from then on')
ESTIMATE_WITHOUT_END = gettext_lazy('%(phase)s: estimated from its loads, no clamp')
NO_ESTIMATE = '—'
END_WITHOUT_ITS_PHASE = gettext_lazy(
    'The end of an estimate needs its phase: keep the estimated phase, as the minutes before the end still count '
    'by the estimate',
)
UNTIL_FORMAT = 'd.m H:i'


@admin.register(Outage)
class OutageAdmin(admin.ModelAdmin):
    list_display = ('began_at', 'ended_at', 'cause', 'cause_marked_at')
    list_filter = ('cause',)

    def has_delete_permission(self, request: HttpRequest, obj: Outage | None = None) -> bool:
        return (obj is None or obj.boot_id is None) and super().has_delete_permission(request, obj)


@admin.register(Load)
class LoadAdmin(admin.ModelAdmin):
    list_display = (
        'priority',
        'name',
        'kind',
        'zone',
        'device',
        'heat_source',
        'phase',
        'nominal_amps',
        'learned_phase',
        'learned_amps',
        'learning_samples',
        'live',
    )
    list_display_links = ('name',)
    list_editable = ('phase', 'nominal_amps', 'live')
    readonly_fields = (
        'learned_phase',
        'learned_amps',
        'learning_samples',
        'shed_at',
        'shed_reason',
        'shed_phase',
        'shed_was_on',
        'shed_device',
        'shed_handed_back',
    )

    def get_readonly_fields(self, request: HttpRequest, obj: Load | None = None) -> tuple[str, ...]:
        fields = tuple(super().get_readonly_fields(request, obj))
        if not _shed_live(obj):
            return fields

        return (*fields, *SHED_IDENTITY_FIELDS)

    def has_delete_permission(self, request: HttpRequest, obj: Load | None = None) -> bool:
        return not _shed_live(obj) and super().has_delete_permission(request, obj)


class LoadSettingsAdminForm(forms.ModelForm):
    class Meta:
        model = LoadSettings
        fields = '__all__'

    def clean(self) -> dict[str, Any]:
        super().clean()
        data = self.cleaned_data
        if data.get('estimated_until') is not None and not data.get('estimated_phase'):
            self.add_error('estimated_phase', str(END_WITHOUT_ITS_PHASE))
        return data


@admin.register(LoadSettings)
class LoadSettingsAdmin(admin.ModelAdmin):
    form = LoadSettingsAdminForm
    list_display = (
        '__str__',
        'load_management_live',
        'start_ceiling_amps',
        'shed_amps',
        'restore_amps',
        'estimate',
    )

    @admin.display(description=gettext_lazy('Estimate'))
    def estimate(self, obj: LoadSettings) -> str:
        if not obj.estimated_phase:
            return NO_ESTIMATE

        phase = obj.estimated_phase.upper()
        if obj.estimated_until is None:
            return str(ESTIMATE_WITHOUT_END) % {'phase': phase}

        until = date_format(timezone.localtime(obj.estimated_until), UNTIL_FORMAT)
        return str(ESTIMATE_UNTIL) % {'phase': phase, 'until': until}

    def has_add_permission(self, request: HttpRequest) -> bool:  # noqa: ARG002
        return not LoadSettings.objects.exists()

    def has_delete_permission(self, request: HttpRequest, obj: LoadSettings | None = None) -> bool:  # noqa: ARG002
        return False


def _shed_live(load: Load | None) -> bool:
    return load is not None and load.shed_at is not None and not load.shed_handed_back
