"""Small vectorized geometry helpers (NumPy). Distances are in statute miles."""

import numpy as np

EARTH_RADIUS_MILES = 3958.7613


def to_xyz(lat, lon) -> np.ndarray:
    """Lat/lon (degrees) to 3D points on a sphere of Earth's radius, in miles.

    Euclidean (chord) distance between these points is within 0.01% of the
    great-circle distance for the short distances we compare (< 50 mi).
    """
    lat_r = np.radians(np.asarray(lat, dtype=float))
    lon_r = np.radians(np.asarray(lon, dtype=float))
    cos_lat = np.cos(lat_r)
    return EARTH_RADIUS_MILES * np.column_stack(
        (cos_lat * np.cos(lon_r), cos_lat * np.sin(lon_r), np.sin(lat_r))
    )


def haversine_miles(lat1, lon1, lat2, lon2) -> np.ndarray:
    lat1, lon1, lat2, lon2 = (
        np.radians(np.asarray(v, dtype=float)) for v in (lat1, lon1, lat2, lon2)
    )
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def cumulative_miles(latlon: np.ndarray) -> np.ndarray:
    """Cumulative distance along a polyline of (lat, lon) rows, starting at 0."""
    if len(latlon) < 2:
        return np.zeros(len(latlon))
    seg = haversine_miles(latlon[:-1, 0], latlon[:-1, 1], latlon[1:, 0], latlon[1:, 1])
    return np.concatenate(([0.0], np.cumsum(seg)))


def densify(latlon: np.ndarray, cum: np.ndarray, max_step_miles: float = 1.0):
    """Insert interpolated points so no two consecutive points are > max_step_miles apart.

    Returns (points, cumulative miles). Linear interpolation in lat/lon is accurate
    enough at a 1-mile step.
    """
    if len(latlon) < 2:
        return latlon.copy(), cum.copy()
    seg = np.diff(cum)
    pieces = np.maximum(1, np.ceil(seg / max_step_miles).astype(int))
    # Fractions 0, 1/n, ..., (n-1)/n for each segment; the final point is appended at the end.
    starts = np.repeat(np.arange(len(seg)), pieces)
    offsets = np.arange(pieces.sum()) - np.repeat(np.cumsum(pieces) - pieces, pieces)
    frac = offsets / np.repeat(pieces, pieces)
    pts = latlon[starts] + (latlon[starts + 1] - latlon[starts]) * frac[:, None]
    miles = cum[starts] + seg[starts] * frac
    return np.vstack((pts, latlon[-1:])), np.concatenate((miles, cum[-1:]))
