"""Orchestrates a route plan: route -> stations near it -> cheapest fuel stops -> response."""

import uuid

import numpy as np
from django.conf import settings
from django.core.cache import cache

from .corridor import find_candidates
from .errors import LocationError
from .geocoding import Location
from .geometry import cumulative_miles, densify
from .optimizer import plan_fuel
from .ors_client import get_route
from .station_index import get_index

PLAN_KEY = "plan:v1:{}"
GEOMETRY_STEP_MILES = 0.2  # resolution of the geometry returned to clients


def _thin_geometry(latlon: np.ndarray, miles: np.ndarray, keep: list[int]) -> list[list[float]]:
    """Drop points closer than GEOMETRY_STEP_MILES to the last kept one (smaller payloads)."""
    selected = np.zeros(len(latlon), dtype=bool)
    selected[[0, len(latlon) - 1, *keep]] = True
    last = -np.inf
    for i, m in enumerate(miles):
        if m - last >= GEOMETRY_STEP_MILES:
            selected[i] = True
            last = m
    pts = latlon[selected]
    return np.round(pts[:, ::-1], 5).tolist()  # GeoJSON order: lon, lat


def _check_points(points: list[Location]) -> None:
    for a, b in zip(points, points[1:], strict=False):
        if round(a.lat, 4) == round(b.lat, 4) and round(a.lon, 4) == round(b.lon, 4):
            raise LocationError(
                f'Consecutive points are the same place ("{a.query}" and "{b.query}").'
            )


def plan_route(
    start: Location,
    finish: Location,
    stops: list[Location] | None = None,
    current_fuel_pct: float = 0.0,
    corridor_miles: float | None = None,
    stop_cost: float | None = None,
) -> dict:
    stops = stops or []
    corridor = corridor_miles or settings.DEFAULT_CORRIDOR_MILES
    stop_cost = settings.DEFAULT_STOP_COST if stop_cost is None else stop_cost
    max_range, mpg = settings.VEHICLE_MAX_RANGE_MILES, settings.VEHICLE_MPG
    points = [start, *stops, finish]
    _check_points(points)

    route, cache_hit = get_route([(p.lat, p.lon) for p in points])

    # Mile markers along the polyline, scaled to the provider's road distance.
    miles = cumulative_miles(route.latlon)
    if miles[-1] > 0:
        miles *= route.distance_miles / miles[-1]
    total = float(miles[-1])
    waypoint_miles = [float(miles[i]) for i in route.waypoint_indices]

    dense_latlon, dense_miles = densify(route.latlon, miles, max_step_miles=1.0)
    stations = get_index()
    candidates = find_candidates(stations, dense_latlon, dense_miles, corridor)
    fuel = plan_fuel(
        candidates,
        total_miles=total,
        initial_fuel_miles=current_fuel_pct / 100.0 * max_range,
        max_range_miles=max_range,
        mpg=mpg,
        stop_cost=stop_cost,
    )

    def pct(fuel_miles: float) -> float:
        return round(100.0 * fuel_miles / max_range, 1)

    fuel_stops = []
    for n, p in enumerate(fuel.purchases, start=1):
        c = p.station
        fuel_stops.append(
            {
                "order": n,
                **stations.details(c.index),
                "mile_marker": round(p.mile, 1),
                "off_route_miles": round(c.off_route_miles, 1),
                "fuel_on_arrival_pct": pct(p.fuel_on_arrival_miles),
                "price_per_gallon": round(p.price, 3),
                "gallons": round(p.gallons, 2),
                "cost": round(p.cost, 2),
            }
        )

    labels = [p.label for p in points]
    legs = [
        {
            "from": labels[k],
            "to": labels[k + 1],
            "distance_miles": round(leg["distance_miles"], 1),
            "duration_hours": round(leg["duration_hours"], 2),
        }
        for k, leg in enumerate(route.legs)
    ]
    total_gallons = fuel.total_gallons
    plan_id = uuid.uuid4().hex
    result = {
        "plan_id": plan_id,
        "start": start.as_dict(),
        "stops": [
            {"order": k, **s.as_dict(), "mile_marker": round(waypoint_miles[k], 1)}
            for k, s in enumerate(stops, start=1)
        ],
        "finish": finish.as_dict(),
        "route": {
            "distance_miles": round(route.distance_miles, 1),
            "duration_hours": round(route.duration_hours, 2),
            "legs": legs,
            "geometry": {
                "type": "LineString",
                "coordinates": _thin_geometry(route.latlon, miles, list(route.waypoint_indices)),
            },
        },
        "fuel_stops": fuel_stops,
        "summary": {
            "total_gallons": round(total_gallons, 2),
            "total_cost": round(fuel.total_cost, 2),
            "avg_price_per_gallon": round(fuel.total_cost / total_gallons, 3)
            if total_gallons
            else None,
            "num_fuel_stops": len(fuel_stops),
            "starting_fuel_pct": round(current_fuel_pct, 1),
            "fuel_at_arrival_pct": pct(fuel.fuel_at_arrival_miles),
            "mpg": mpg,
            "max_range_miles": max_range,
            "corridor_miles": corridor,
            "stop_cost": stop_cost,
            "stations_considered": len(candidates),
        },
        "assumptions": [
            f"Vehicle range {max_range:.0f} miles at {mpg:.0f} mpg "
            f"({max_range / mpg:.0f} gallon tank).",
            "Fuel already in the tank at the start is not counted in total_cost.",
            f"Stops minimise fuel cost plus ${stop_cost:g} per stop (driver time); "
            "total_cost is the fuel bill only.",
            f"Stations within {corridor:g} miles of the route are considered; "
            "detours are not charged.",
            "Station positions are their city's centre (the price file has no coordinates).",
        ],
    }
    cache.set(PLAN_KEY.format(plan_id), result, settings.PLAN_CACHE_TTL_SECONDS)
    return result | {"_cache_hit": cache_hit}


def get_cached_plan(plan_id: str) -> dict | None:
    return cache.get(PLAN_KEY.format(plan_id))
