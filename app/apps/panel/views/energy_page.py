from django.contrib.auth.mixins import LoginRequiredMixin
from django.utils import timezone
from django.views.generic import TemplateView

from apps.panel.forms.meter_reading import MeterReadingForm
from apps.tariffs.usecases.get_energy_summary import GetEnergySummaryInputDTO, GetEnergySummaryUseCase


class EnergyPageView(LoginRequiredMixin, TemplateView):
    template_name = 'panel/energy.html'

    def get_context_data(self, **kwargs: object) -> dict[str, object]:
        context = super().get_context_data(**kwargs)
        now = timezone.now()
        context['energy'] = GetEnergySummaryUseCase.init().execute(GetEnergySummaryInputDTO(now=now))
        context['reading_form'] = MeterReadingForm.at(timezone.localtime(now))
        context['outcome'] = None
        return context
