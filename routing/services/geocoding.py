"""Turn user input into a point inside the USA, without any network call.

Accepted inputs:
  * "City, ST"            -> looked up in the offline city list
  * "41.88,-87.63"        -> coordinates as a string (handy for GET requests)
  * {"lat": .., "lon": ..} -> coordinates
"""

import re
from dataclasses import dataclass

from .errors import LocationError
from .gazetteer import get_gazetteer

# Rough boxes for the contiguous US, Alaska and Hawaii; a point must also be close to a US city.
_US_BOXES = (
    (24.3, 49.5, -125.0, -66.8),
    (51.0, 71.6, -180.0, -129.9),
    (18.8, 22.4, -160.4, -154.7),
)
MAX_MILES_FROM_US_CITY = 30.0
_COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


@dataclass(frozen=True)
class Location:
    query: str
    label: str
    lat: float
    lon: float

    def as_dict(self) -> dict:
        return {
            "query": self.query,
            "label": self.label,
            "lat": round(self.lat, 6),
            "lon": round(self.lon, 6),
        }


def _in_us_box(lat: float, lon: float) -> bool:
    return any(a <= lat <= b and c <= lon <= d for a, b, c, d in _US_BOXES)


def resolve_coordinates(lat: float, lon: float, query: str | None = None) -> Location:
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise LocationError(f"Coordinates out of range: {lat}, {lon}.")
    place, miles = get_gazetteer().nearest(lat, lon)
    if not _in_us_box(lat, lon) or miles > MAX_MILES_FROM_US_CITY:
        raise LocationError(f"Location {lat:.4f}, {lon:.4f} is not inside the USA.")
    label = place.label if miles < 1 else f"near {place.label}"
    return Location(query or f"{lat},{lon}", label, lat, lon)


def resolve_text(text: str) -> Location:
    text = text.strip()
    match = _COORD_RE.match(text)
    if match:
        return resolve_coordinates(float(match[1]), float(match[2]), query=text)
    city, sep, state = text.rpartition(",")
    if not sep or not city.strip() or len(state.strip()) != 2:
        raise LocationError(f'Use "City, ST" (e.g. "Chicago, IL") or "lat,lon"; got "{text}".')
    place = get_gazetteer().lookup(city, state)
    if place is None:
        raise LocationError(f'Unknown US city "{text}".')
    return Location(text, place.label, place.lat, place.lon)


def resolve(value) -> Location:
    if isinstance(value, str):
        return resolve_text(value)
    if isinstance(value, dict) and {"lat", "lon"} <= value.keys():
        try:
            lat, lon = float(value["lat"]), float(value["lon"])
        except (TypeError, ValueError) as exc:
            raise LocationError("lat and lon must be numbers.") from exc
        return resolve_coordinates(lat, lon)
    raise LocationError('A location is a "City, ST" string or an object with "lat" and "lon".')
