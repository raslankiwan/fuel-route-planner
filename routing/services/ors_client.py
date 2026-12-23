"""OpenRouteService directions client: one HTTP call per route, cached by its waypoints."""

import hashlib
import json
import logging
from dataclasses import dataclass

import numpy as np
import requests
from django.conf import settings
from django.core.cache import cache

from .errors import RouteNotFound, RoutingNotConfigured, RoutingProviderError
from .geometry import cumulative_miles

logger = logging.getLogger(__name__)

METERS_PER_MILE = 1609.344
# ORS error codes meaning "no route for these points" rather than a server problem.
_NO_ROUTE_CODES = {2004, 2009, 2010}

_session = requests.Session()


@dataclass
class Route:
    latlon: np.ndarray  # (N, 2) lat, lon
    distance_miles: float
    duration_hours: float
    legs: list[dict]  # [{"distance_miles", "duration_hours"}], one per leg
    waypoint_indices: list[int]  # index in latlon of each input point

    def to_cache(self) -> dict:
        return {
            "latlon": self.latlon.round(6).tolist(),
            "distance_miles": self.distance_miles,
            "duration_hours": self.duration_hours,
            "legs": self.legs,
            "waypoint_indices": self.waypoint_indices,
        }

    @classmethod
    def from_cache(cls, data: dict) -> "Route":
        return cls(
            np.asarray(data["latlon"], dtype=float),
            data["distance_miles"],
            data["duration_hours"],
            data["legs"],
            data["waypoint_indices"],
        )


def cache_key(points: list[tuple[float, float]], profile: str) -> str:
    rounded = [(round(lat, 4), round(lon, 4)) for lat, lon in points]
    digest = hashlib.sha256(json.dumps([profile, rounded]).encode()).hexdigest()
    return f"route:v1:{digest}"


def _legs_from_geometry(latlon, way_points, distance_miles, duration_hours) -> list[dict]:
    """Per-leg distance/duration when ORS omits `segments` (it does with instructions=false).

    Leg lengths come from the polyline between waypoints, scaled to the road distance;
    duration is split in proportion to distance.
    """
    miles = cumulative_miles(latlon)
    total = float(miles[-1]) or 1.0
    legs = []
    for a, b in zip(way_points, way_points[1:], strict=False):
        share = float(miles[b] - miles[a]) / total
        legs.append(
            {"distance_miles": share * distance_miles, "duration_hours": share * duration_hours}
        )
    return legs


def _parse(payload: dict, n_points: int) -> Route:
    try:
        feature = payload["features"][0]
        coords = np.asarray(feature["geometry"]["coordinates"], dtype=float)[:, :2]
        props = feature["properties"]
        summary = props.get("summary", {})
        segments = props.get("segments", [])
        way_points = [int(i) for i in props.get("way_points", [0, len(coords) - 1])]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RoutingProviderError("Routing provider returned an unexpected response.") from exc
    if len(coords) < 2 or len(way_points) != n_points:
        raise RoutingProviderError("Routing provider returned an incomplete route.")
    latlon = coords[:, ::-1].copy()  # ORS gives lon, lat
    distance_miles = (
        summary.get("distance", sum(s.get("distance", 0) for s in segments)) / METERS_PER_MILE
    )
    duration_hours = summary.get("duration", sum(s.get("duration", 0) for s in segments)) / 3600
    if len(segments) == n_points - 1:
        legs = [
            {
                "distance_miles": s.get("distance", 0.0) / METERS_PER_MILE,
                "duration_hours": s.get("duration", 0.0) / 3600,
            }
            for s in segments
        ]
    else:
        legs = _legs_from_geometry(latlon, way_points, distance_miles, duration_hours)
    return Route(latlon, distance_miles, duration_hours, legs, way_points)


def _request(points: list[tuple[float, float]], profile: str) -> dict:
    if not settings.ORS_API_KEY:
        raise RoutingNotConfigured(
            "ORS_API_KEY is not set: add it to .env locally, or to the host's environment "
            "variables (e.g. Vercel project settings)."
        )
    url = f"{settings.ORS_BASE_URL}/v2/directions/{profile}/geojson"
    body = {
        "coordinates": [[lon, lat] for lat, lon in points],
        "instructions": False,
        "radiuses": [settings.ORS_SNAP_RADIUS_METERS] * len(points),
    }
    headers = {"Authorization": settings.ORS_API_KEY, "Content-Type": "application/json"}
    try:
        resp = _session.post(url, json=body, headers=headers, timeout=settings.ORS_TIMEOUT_SECONDS)
    except requests.Timeout as exc:
        raise RoutingProviderError("Routing provider timed out.") from exc
    except requests.RequestException as exc:
        raise RoutingProviderError("Could not reach the routing provider.") from exc

    if resp.status_code == 200:
        try:
            return resp.json()
        except ValueError as exc:
            raise RoutingProviderError("Routing provider returned invalid JSON.") from exc

    try:
        error = resp.json().get("error", {})
        code, message = error.get("code"), error.get("message", "")
    except (ValueError, AttributeError):
        code, message = None, ""
    logger.warning("ORS error %s code=%s: %s", resp.status_code, code, message)
    if code in _NO_ROUTE_CODES or resp.status_code == 404:
        raise RouteNotFound(message or "No drivable route between these points.")
    if resp.status_code in (401, 403):
        raise RoutingNotConfigured("Routing provider rejected the API key.")
    if resp.status_code == 429:
        raise RoutingProviderError("Routing provider rate limit reached; try again shortly.")
    raise RoutingProviderError(f"Routing provider error (HTTP {resp.status_code}).")


def get_route(points: list[tuple[float, float]], profile: str | None = None) -> tuple[Route, bool]:
    """Return (route, cache_hit). Makes at most one HTTP call, with all points as waypoints."""
    profile = profile or settings.ORS_PROFILE
    key = cache_key(points, profile)
    cached = cache.get(key)
    if cached is not None:
        return Route.from_cache(cached), True
    route = _parse(_request(points, profile), len(points))
    cache.set(key, route.to_cache(), settings.ROUTE_CACHE_TTL_SECONDS)
    return route, False
