import logging

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import AnalyzeSerializer
from .services import analysis
from .services.geocoding import GeocodeError, search_places
from .services.routing_provider import NoRouteError, OSRMClient, RoutingError
from .services.weather import WeatherError

log = logging.getLogger(__name__)


@api_view(["GET"])
@throttle_classes([])
def health(request):
    return Response({"status": "ok"})


class GeocodeView(APIView):
    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if len(q) < 2:
            return Response([])
        try:
            return Response(search_places(q, settings.HTTP_USER_AGENT))
        except GeocodeError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)


class AnalyzeView(APIView):
    def post(self, request):
        ser = AnalyzeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data

        osrm = OSRMClient(settings.OSRM_BASE_URL, settings.HTTP_USER_AGENT)
        try:
            result = analysis.analyze(
                origin=dict(d["origin"]),
                destination=dict(d["destination"]),
                departure_ts=d["departure"].timestamp(),
                load_lbs=d["load_lbs"],
                interval_setting=d["interval"],
                hos=d["hos"],
                osrm=osrm,
                truck_factor=settings.TRUCK_SPEED_FACTOR,
            )
        except NoRouteError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        except (RoutingError, WeatherError) as exc:
            log.exception("upstream failure")
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        return Response(result)
