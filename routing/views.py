import time

from django.db import connection
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.views.generic import TemplateView
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import RoutePlanRequestSerializer
from .services.errors import LocationError, PlannerError, StationDataMissing
from .services.gazetteer import get_gazetteer
from .services.geocoding import resolve_coordinates
from .services.planner import get_cached_plan, plan_route
from .services.station_index import get_index

MAX_PLACES = 20


class QueryCounter:
    """Counts SQL queries run inside a `connection.execute_wrapper` block."""

    def __init__(self):
        self.count = 0

    def __call__(self, execute, sql, params, many, context):
        self.count += 1
        return execute(sql, params, many, context)


def error_response(code: str, detail, http_status: int) -> Response:
    return Response({"error": code, "detail": detail}, status=http_status)


class RoutePlanView(APIView):
    """Plan the cheapest fuel stops for a route. POST JSON, or GET with query parameters."""

    def get(self, request):
        return self._plan(
            request, RoutePlanRequestSerializer.from_query_params(request.query_params)
        )

    def post(self, request):
        return self._plan(request, request.data)

    def _plan(self, request, data):
        started = time.perf_counter()
        counter = QueryCounter()
        with connection.execute_wrapper(counter):
            serializer = RoutePlanRequestSerializer(data=data)
            if not serializer.is_valid():
                return error_response(
                    "invalid_request", serializer.errors, status.HTTP_400_BAD_REQUEST
                )
            v = serializer.validated_data
            try:
                result = plan_route(
                    start=v["start"],
                    finish=v["finish"],
                    stops=v["stops"],
                    current_fuel_pct=v["current_fuel_pct"],
                    corridor_miles=v["corridor_miles"],
                    stop_cost=v["stop_cost"],
                )
            except PlannerError as exc:
                return Response(exc.as_dict(), status=exc.status_code)

        cache_hit = result.pop("_cache_hit")
        result["map_url"] = request.build_absolute_uri(
            reverse("routing:map", args=[result["plan_id"]])
        )
        result["meta"] = {
            "routing_api_calls": 0 if cache_hit else 1,
            "cache_hit": cache_hit,
            "db_queries": counter.count,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
        return Response(result)


class PlacesView(APIView):
    """Autocomplete US cities from the offline list: ?q=chic&limit=10"""

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if len(q) < 2:
            return error_response("invalid_request", "q must be at least 2 characters.", 400)
        try:
            limit = max(1, min(int(request.query_params.get("limit", 10)), MAX_PLACES))
        except ValueError:
            return error_response("invalid_request", "limit must be an integer.", 400)
        places = get_gazetteer().search(q, limit=limit)
        return Response(
            {"results": [{"label": p.label, "lat": p.lat, "lon": p.lon} for p in places]}
        )


class NearestPlaceView(APIView):
    """Label a map click: ?lat=..&lon=.. -> nearest US city, or 400 if outside the USA."""

    def get(self, request):
        try:
            lat = float(request.query_params["lat"])
            lon = float(request.query_params["lon"])
        except (KeyError, ValueError):
            return error_response("invalid_request", "lat and lon are required numbers.", 400)
        try:
            loc = resolve_coordinates(lat, lon)
        except LocationError as exc:
            return Response(exc.as_dict(), status=exc.status_code)
        return Response({"label": loc.label, "lat": lat, "lon": lon})


def map_view(request, plan_id: str):
    plan = get_cached_plan(plan_id)
    if plan is None:
        raise Http404("This plan has expired or does not exist.")
    return render(request, "routing/map.html", {"plan": plan})


class HealthView(APIView):
    """Liveness/readiness for Docker and load balancers: the station index must be loaded."""

    def get(self, request):
        try:
            stations = len(get_index())
        except StationDataMissing as exc:
            return Response({"status": "unavailable", "detail": exc.message}, status=503)
        return Response({"status": "ok", "stations": stations})


class PlannerView(TemplateView):
    template_name = "routing/planner.html"
