from django.utils import timezone
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.panel.serializers.energy_summary import EnergySummarySerializer
from apps.tariffs.usecases.get_energy_summary import GetEnergySummaryInputDTO, GetEnergySummaryUseCase


class EnergyApiView(APIView):
    def get(self, _request: Request) -> Response:
        output = GetEnergySummaryUseCase.init().execute(GetEnergySummaryInputDTO(now=timezone.now()))
        return Response(EnergySummarySerializer(output).data)
