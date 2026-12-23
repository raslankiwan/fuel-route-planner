"""All fuel stations held in memory as NumPy arrays, loaded with a single query.

The request path never touches the database: the index is built once per process
and rebuilt only when `load_stations` bumps the data version in the cache.
"""

import csv
import threading
from dataclasses import dataclass

import numpy as np
from django.conf import settings
from django.core.cache import cache

from ..models import FuelStation
from .errors import StationDataMissing
from .geometry import to_xyz

VERSION_KEY = "stations:version"
FIELDS = ("opis_id", "name", "address", "city", "state", "price", "lat", "lon")


@dataclass
class StationIndex:
    opis_id: np.ndarray
    name: list[str]
    address: list[str]
    city: list[str]
    state: list[str]
    price: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    xyz: np.ndarray
    version: str | None = None

    def __len__(self) -> int:
        return len(self.opis_id)

    @classmethod
    def from_rows(cls, rows, version: str | None = None) -> "StationIndex":
        if not rows:
            raise StationDataMissing(
                "No fuel stations loaded. Run `python manage.py load_stations`."
            )
        cols = list(zip(*rows, strict=True))
        lat = np.asarray(cols[6], dtype=float)
        lon = np.asarray(cols[7], dtype=float)
        return cls(
            opis_id=np.asarray(cols[0], dtype=np.int64),
            name=list(cols[1]),
            address=list(cols[2]),
            city=list(cols[3]),
            state=list(cols[4]),
            price=np.asarray([float(p) for p in cols[5]]),
            lat=lat,
            lon=lon,
            xyz=to_xyz(lat, lon),
            version=version,
        )

    def details(self, i: int) -> dict:
        return {
            "opis_id": int(self.opis_id[i]),
            "name": self.name[i],
            "address": self.address[i],
            "city": self.city[i],
            "state": self.state[i],
            "lat": round(float(self.lat[i]), 6),
            "lon": round(float(self.lon[i]), 6),
        }


_lock = threading.Lock()
_index: StationIndex | None = None


CSV_VERSION = "csv"


def rows_from_csv(path) -> list[tuple]:
    """The same columns as the database query (FIELDS), read from the geocoded CSV."""
    with open(path, newline="", encoding="utf-8") as f:
        return [
            (
                int(r["opis_id"]),
                r["name"],
                r["address"],
                r["city"],
                r["state"],
                float(r["price"]),
                float(r["lat"]),
                float(r["lon"]),
            )
            for r in csv.DictReader(f)
        ]


def current_version() -> str | None:
    if settings.STATIONS_SOURCE == "csv":
        return CSV_VERSION
    return cache.get(VERSION_KEY)


def get_index() -> StationIndex:
    """Return the cached index; rebuild it (1 query) if missing or the data version changed."""
    global _index
    version = current_version()
    if _index is not None and _index.version == version:
        return _index
    with _lock:
        if _index is None or _index.version != version:
            if settings.STATIONS_SOURCE == "csv":
                rows = rows_from_csv(settings.STATIONS_CSV)
            else:
                rows = list(FuelStation.objects.order_by().values_list(*FIELDS))
            _index = StationIndex.from_rows(rows, version)
    return _index


def reset_index() -> None:
    global _index
    with _lock:
        _index = None
