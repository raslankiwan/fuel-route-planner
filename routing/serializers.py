from django.conf import settings
from rest_framework import serializers

from .services.errors import LocationError
from .services.geocoding import resolve


class LocationField(serializers.Field):
    """'City, ST', 'lat,lon' or {"lat": .., "lon": ..}, resolved offline to a US point."""

    default_error_messages = {"invalid": "Invalid location."}

    def to_internal_value(self, data):
        try:
            return resolve(data)
        except LocationError as exc:
            raise serializers.ValidationError(exc.message) from exc

    def to_representation(self, value):
        return value.as_dict()


class RoutePlanRequestSerializer(serializers.Serializer):
    start = LocationField()
    finish = LocationField()
    stops = serializers.ListField(
        child=LocationField(),
        required=False,
        default=list,
        max_length=settings.MAX_INTERMEDIATE_STOPS,
    )
    current_fuel_pct = serializers.FloatField(
        min_value=0, max_value=100, required=False, default=0.0
    )
    corridor_miles = serializers.FloatField(
        min_value=1,
        max_value=settings.MAX_CORRIDOR_MILES,
        required=False,
        default=settings.DEFAULT_CORRIDOR_MILES,
    )
    stop_cost = serializers.FloatField(
        min_value=0,
        max_value=settings.MAX_STOP_COST,
        required=False,
        default=settings.DEFAULT_STOP_COST,
    )

    @staticmethod
    def from_query_params(params) -> dict:
        """GET form: ?start=..&finish=..&stops=A|B&current_fuel_pct=40 (other fields by name)."""
        data = {
            k: params[k]
            for k in ("start", "finish", "current_fuel_pct", "corridor_miles", "stop_cost")
            if k in params
        }
        stops = params.get("stops")
        if stops:
            data["stops"] = [s for s in (part.strip() for part in stops.split("|")) if s]
        return data
