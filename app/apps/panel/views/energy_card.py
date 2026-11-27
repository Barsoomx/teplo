from django.contrib.auth.mixins import LoginRequiredMixin
from django.utils import timezone
from django.views.generic import TemplateView

from apps.tariffs.usecases.get_energy_summary import GetEnergySummaryInputDTO, GetEnergySummaryUseCase


class EnergyCardView(LoginRequiredMixin, TemplateView):
    template_name = 'panel/_energy_card.html'

    def get_context_data(self, **kwargs: object) -> dict[str, object]:
        context = super().get_context_data(**kwargs)
        context['energy'] = GetEnergySummaryUseCase.init().execute(GetEnergySummaryInputDTO(now=timezone.now()))
        return context
