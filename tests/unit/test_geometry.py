import numpy as np
import pytest

from routing.services.geometry import cumulative_miles, densify, haversine_miles, to_xyz


def test_haversine_chicago_to_denver():
    assert float(haversine_miles(41.8781, -87.6298, 39.7392, -104.9903)) == pytest.approx(
        920, rel=0.01
    )


def test_chord_distance_matches_great_circle_for_short_hops():
    a, b = to_xyz([40.0, 40.1], [-100.0, -100.1])
    assert np.linalg.norm(a - b) == pytest.approx(
        float(haversine_miles(40.0, -100.0, 40.1, -100.1)), rel=1e-4
    )


def test_cumulative_and_densify():
    line = np.array([[40.0, -100.0], [40.0, -99.0], [40.0, -99.0]])
    cum = cumulative_miles(line)
    assert cum[0] == 0 and cum[1] == pytest.approx(53, rel=0.02) and cum[2] == cum[1]
    pts, miles = densify(line, cum, max_step_miles=1.0)
    assert np.all(np.diff(miles) <= 1.0 + 1e-9)
    assert miles[-1] == pytest.approx(cum[-1])
    assert tuple(pts[-1]) == (40.0, -99.0)


def test_degenerate_lines():
    single = np.array([[40.0, -100.0]])
    assert cumulative_miles(single).tolist() == [0.0]
    pts, miles = densify(single, np.zeros(1))
    assert len(pts) == 1 and miles.tolist() == [0.0]
