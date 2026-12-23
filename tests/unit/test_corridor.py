import numpy as np
import pytest

from routing.services.corridor import find_candidates
from routing.services.geometry import cumulative_miles, densify
from routing.services.station_index import StationIndex


def index(rows):
    # rows: (opis_id, lat, lon, price)
    return StationIndex.from_rows(
        [(i, f"S{i}", "addr", "City", "NE", price, lat, lon) for i, lat, lon, price in rows]
    )


@pytest.fixture
def route():
    line = np.array([[40.0, -100.0], [40.0, -98.0]])  # ~106 miles due east
    return densify(line, cumulative_miles(line))


def test_corridor_filter_and_mile_markers(route):
    latlon, miles = route
    stations = index(
        [
            (1, 40.0, -99.0, 3.0),  # on the route, about halfway
            (2, 40.1, -99.5, 3.1),  # ~7 mi north
            (3, 40.3, -99.5, 3.2),  # ~21 mi north: outside a 10 mi corridor
            (4, 45.0, -80.0, 1.0),  # far away
            (5, 40.0, -100.1, 2.0),  # ~5 mi before the start: clamps to mile 0
        ]
    )
    found = {c.index: c for c in find_candidates(stations, latlon, miles, corridor_miles=10)}
    ids = {int(stations.opis_id[i]) for i in found}
    assert ids == {1, 2, 5}
    by_id = {int(stations.opis_id[i]): c for i, c in found.items()}
    assert by_id[1].mile == pytest.approx(miles[-1] / 2, abs=1)
    assert by_id[1].off_route_miles < 0.5
    assert by_id[2].off_route_miles == pytest.approx(6.9, abs=0.3)
    assert by_id[5].mile == 0
    ordered = find_candidates(stations, latlon, miles, corridor_miles=10)
    assert [c.mile for c in ordered] == sorted(c.mile for c in ordered)


def test_keeps_cheapest_in_each_mile_bucket(route):
    latlon, miles = route
    stations = index([(1, 40.0, -99.0, 3.5), (2, 40.001, -99.0, 3.1), (3, 40.002, -99.0, 3.1)])
    found = find_candidates(stations, latlon, miles, corridor_miles=10)
    assert len(found) == 1 and found[0].price == 3.1


def test_no_station_near_route(route):
    latlon, miles = route
    assert find_candidates(index([(1, 30.0, -80.0, 3.0)]), latlon, miles, corridor_miles=10) == []


def test_mile_markers_are_cumulative_across_legs():
    line = np.array([[40.0, -100.0], [40.0, -99.0], [41.0, -99.0]])
    latlon, miles = densify(line, cumulative_miles(line))
    stations = index([(1, 40.5, -99.0, 3.0)])
    (c,) = find_candidates(stations, latlon, miles, corridor_miles=5)
    first_leg = cumulative_miles(line)[1]
    assert c.mile == pytest.approx(first_leg + 34.5, abs=1.5)
