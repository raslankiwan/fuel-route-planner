"""Offline US city list: name lookup, prefix search and nearest-city queries.

Loaded once per process from data/us_cities.csv (kelvins/US-Cities-Database, MIT).
No database and no network access.
"""

import bisect
import csv
import re
import threading
from dataclasses import dataclass
from functools import cached_property

from django.conf import settings
from scipy.spatial import cKDTree

from .geometry import to_xyz

_ABBREVIATIONS = (
    (re.compile(r"^st\s"), "saint "),
    (re.compile(r"^ste\s"), "sainte "),
    (re.compile(r"^ft\s"), "fort "),
    (re.compile(r"^mt\s"), "mount "),
)


def normalize_city(name: str) -> str:
    """Lowercase, drop punctuation, collapse spaces, expand St/Ft/Mt prefixes."""
    s = re.sub(r"[.'`]", "", name.strip().lower())
    s = re.sub(r"[\s\-]+", " ", s)
    for pattern, replacement in _ABBREVIATIONS:
        s = pattern.sub(replacement, s)
    return s


@dataclass(frozen=True)
class Place:
    city: str
    state: str
    lat: float
    lon: float

    @property
    def label(self) -> str:
        return f"{self.city}, {self.state}"


class Gazetteer:
    def __init__(self, places: list[Place]):
        self.places = places
        self._by_key: dict[tuple[str, str], Place] = {}
        for p in places:
            # Keep the first entry when a city name repeats within a state.
            self._by_key.setdefault((normalize_city(p.city), p.state), p)
        self._search_keys = sorted(
            ((normalize_city(p.city), p.state, i) for i, p in enumerate(places)),
            key=lambda t: (t[0], t[1]),
        )

    @classmethod
    def from_csv(cls, path) -> "Gazetteer":
        with open(path, newline="", encoding="utf-8") as f:
            rows = csv.DictReader(f)
            places = [
                Place(
                    r["CITY"].strip(),
                    r["STATE_CODE"].strip(),
                    float(r["LATITUDE"]),
                    float(r["LONGITUDE"]),
                )
                for r in rows
                if r["LATITUDE"] and r["LONGITUDE"]
            ]
        return cls(places)

    @cached_property
    def _tree(self) -> cKDTree:
        return cKDTree(to_xyz([p.lat for p in self.places], [p.lon for p in self.places]))

    def lookup(self, city: str, state: str) -> Place | None:
        return self._by_key.get((normalize_city(city), state.strip().upper()))

    def search(self, query: str, limit: int = 10) -> list[Place]:
        """Prefix search on city name; 'chic' or 'chicago, il'. Results are alphabetical."""
        city_part, _, state_part = query.partition(",")
        prefix = normalize_city(city_part)
        state = state_part.strip().upper()
        if not prefix:
            return []
        start = bisect.bisect_left(self._search_keys, (prefix, ""))
        results: list[Place] = []
        seen: set[tuple[str, str]] = set()
        for key, st, idx in self._search_keys[start:]:
            if not key.startswith(prefix):
                break
            if state and not st.startswith(state):
                continue
            if (key, st) in seen:
                continue
            seen.add((key, st))
            results.append(self.places[idx])
            if len(results) >= limit:
                break
        return results

    def nearest(self, lat: float, lon: float) -> tuple[Place, float]:
        """Nearest city and its distance in miles."""
        dist, idx = self._tree.query(to_xyz([lat], [lon])[0])
        return self.places[int(idx)], float(dist)


_lock = threading.Lock()
_instance: Gazetteer | None = None


def get_gazetteer() -> Gazetteer:
    global _instance
    if _instance is None:
        with _lock:
            if _instance is None:
                _instance = Gazetteer.from_csv(settings.GAZETTEER_CSV)
    return _instance
