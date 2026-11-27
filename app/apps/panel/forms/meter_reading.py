from datetime import datetime

from django import forms
from django.http import QueryDict

from apps.tariffs.domain.energy import ZERO
from apps.tariffs.domain.meter import KWH_MAX, NOTE_MAX_LENGTH

MINUTE_INPUT = '%Y-%m-%dT%H:%M'


def kwh_field() -> forms.DecimalField:
    return forms.DecimalField(
        min_value=ZERO,
        max_value=KWH_MAX,
        max_digits=10,
        decimal_places=3,
        localize=True,
        widget=forms.TextInput(attrs={'inputmode': 'decimal', 'autocomplete': 'off'}),
    )


class MeterReadingForm(forms.Form):
    taken_at = forms.DateTimeField(
        input_formats=[MINUTE_INPUT],
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}, format=MINUTE_INPUT),
    )
    t1_kwh = kwh_field()
    t2_kwh = kwh_field()
    note = forms.CharField(max_length=NOTE_MAX_LENGTH, required=False)

    @classmethod
    def at(cls, now: datetime, data: QueryDict | None = None) -> 'MeterReadingForm':
        return cls(data, initial={'taken_at': now.replace(second=0, microsecond=0)}, auto_id='meter-reading-%s')
