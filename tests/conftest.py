import json

import numpy as np
import pytest
import responses
from django.conf import settings as django_settings
from django.core.cache import cache

from routing.models import FuelStation
from routing.services import station_index
from routing.services.geometry import haversine_miles

ORS_URL = "https://ors.test/v2/directions/driving-car/geojson"
METERS_PER_MILE = 1609.344


@pytest.fixture(autouse=True)
def _isolated(settings):
    settings.ORS_API_KEY = "test-key"
    settings.ORS_BASE_URL = "https://ors.test"
    settings.ORS_PROFILE = "driving-car"
    cache.clear()
    station_index.reset_index()
    yield
    cache.clear()
    station_index.reset_index()


def straight_route(points, per_leg=60):
    """ORS-like GeoJSON for straight lines between (lat, lon) points."""
    coords, way_points, segments = [], [0], []
    for (lat1, lon1), (lat2, lon2) in zip(points, points[1:], strict=False):
        t = np.linspace(0, 1, per_leg + 1)
        leg = np.column_stack((lon1 + (lon2 - lon1) * t, lat1 + (lat2 - lat1) * t))
        if coords:
            leg = leg[1:]
        coords.extend(leg.tolist())
        way_points.append(len(coords) - 1)
        miles = float(haversine_miles(lat1, lon1, lat2, lon2))
        segments.append({"distance": miles * METERS_PER_MILE, "duration": miles / 55 * 3600})
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": coords},
                "properties": {
                    "segments": segments,
                    "summary": {
                        "distance": sum(s["distance"] for s in segments),
                        "duration": sum(s["duration"] for s in segments),
                    },
                    "way_points": way_points,
                },
            }
        ],
    }


@pytest.fixture
def mock_ors():
    """Mock ORS: answers any request with straight lines between the requested points."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:

        def callback(request):
            body = json.loads(request.body)
            pts = [(lat, lon) for lon, lat in body["coordinates"]]
            payload = straight_route(pts)
            del payload["features"][0]["properties"]["segments"]  # like real ORS responses
            return 200, {}, json.dumps(payload)

        rsps.add_callback(
            responses.POST, ORS_URL, callback=callback, content_type="application/json"
        )
        yield rsps


def point_between(a, b, f):
    return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f


@pytest.fixture
def make_stations(db):
    """Create stations at fractions along the straight line a -> b: [(fraction, price), ...]."""

    def _make(a, b, spec, start_id=1):
        rows = []
        for k, (f, price) in enumerate(spec):
            lat, lon = point_between(a, b, f)
            rows.append(
                FuelStation(
                    opis_id=start_id + k,
                    name=f"STATION {start_id + k}",
                    address=f"EXIT {k}",
                    city="Somewhere",
                    state="NE",
                    rack_id=1,
                    price=price,
                    lat=lat,
                    lon=lon,
                )
            )
        FuelStation.objects.bulk_create(rows)
        cache.set(station_index.VERSION_KEY, f"test-{FuelStation.objects.count()}", None)
        return rows

    return _make


@pytest.fixture
def settings_vehicle():
    return django_settings.VEHICLE_MAX_RANGE_MILES, django_settings.VEHICLE_MPG
