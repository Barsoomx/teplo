import structlog
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError, OperationalError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views import View

from apps.core.domain.errors import SettingsRejectedError
from apps.panel.forms.meter_reading import MeterReadingForm
from apps.panel.forms.problems import add_not_saved, add_problems
from apps.tariffs.usecases.get_energy_summary import GetEnergySummaryInputDTO, GetEnergySummaryUseCase
from apps.tariffs.usecases.record_meter_reading import RecordMeterReadingInputDTO, RecordMeterReadingUseCase

logger = structlog.get_logger(__name__)


class RecordMeterReadingView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest) -> HttpResponse:
        now = timezone.now()
        form = MeterReadingForm.at(timezone.localtime(now), request.POST)
        outcome = None
        if form.is_valid():
            data = form.cleaned_data
            try:
                RecordMeterReadingUseCase.init().execute(
                    RecordMeterReadingInputDTO(
                        taken_at=data['taken_at'],
                        t1_kwh=data['t1_kwh'],
                        t2_kwh=data['t2_kwh'],
                        note=data['note'],
                        now=now,
                    ),
                )
            except SettingsRejectedError as error:
                add_problems(form, error.problems)
            except (OperationalError, IntegrityError) as error:
                logger.warning('meter_reading_not_saved', error=str(error))
                add_not_saved(form)
            else:
                outcome = 'saved'
                form = MeterReadingForm.at(timezone.localtime(now))

        energy = GetEnergySummaryUseCase.init().execute(GetEnergySummaryInputDTO(now=now))
        return render(request, 'panel/_energy.html', {'energy': energy, 'reading_form': form, 'outcome': outcome})
