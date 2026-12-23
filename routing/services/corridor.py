"""Find the fuel stations close to a route and where along the route they are."""

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .geometry import to_xyz
from .station_index import StationIndex

MILES_PER_DEGREE_LAT = 69.0


@dataclass(frozen=True)
class Candidate:
    index: int  # row in the StationIndex
    mile: float  # distance along the route of the nearest route point
    off_route_miles: float
    price: float


def find_candidates(
    stations: StationIndex,
    route_latlon: np.ndarray,
    route_miles: np.ndarray,
    corridor_miles: float,
    bucket_miles: float = 1.0,
) -> list[Candidate]:
    """Stations within `corridor_miles` of the (densified) route, sorted by mile marker.

    Within each `bucket_miles` stretch only the cheapest station is kept: two stations
    at the same point of the route are interchangeable except for price.
    """
    # 1) Cheap bounding-box mask to cut ~6,600 stations down to the ones near the route.
    margin_lat = corridor_miles / MILES_PER_DEGREE_LAT + 0.01
    max_abs_lat = min(float(np.abs(route_latlon[:, 0]).max()) + margin_lat, 89.0)
    margin_lon = margin_lat / np.cos(np.radians(max_abs_lat))
    lat_min, lon_min = route_latlon.min(axis=0)
    lat_max, lon_max = route_latlon.max(axis=0)
    mask = (
        (stations.lat >= lat_min - margin_lat)
        & (stations.lat <= lat_max + margin_lat)
        & (stations.lon >= lon_min - margin_lon)
        & (stations.lon <= lon_max + margin_lon)
    )
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []

    # 2) Nearest route point for each remaining station (KD-tree on the route).
    tree = cKDTree(to_xyz(route_latlon[:, 0], route_latlon[:, 1]))
    dist, nearest = tree.query(stations.xyz[idx], distance_upper_bound=corridor_miles)
    keep = np.isfinite(dist)
    idx, dist, nearest = idx[keep], dist[keep], nearest[keep]

    # 3) Cheapest station per mile bucket.
    best: dict[int, Candidate] = {}
    for i, d, n in zip(idx, dist, nearest, strict=True):
        mile = float(route_miles[n])
        cand = Candidate(int(i), mile, float(d), float(stations.price[i]))
        bucket = int(mile // bucket_miles)
        current = best.get(bucket)
        if current is None or (cand.price, cand.off_route_miles) < (
            current.price,
            current.off_route_miles,
        ):
            best[bucket] = cand
    return sorted(best.values(), key=lambda c: (c.mile, c.price))
