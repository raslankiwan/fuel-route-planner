import pytest
import responses
from django.urls import reverse

from routing.models import FuelStation
from routing.services import station_index
from routing.services.gazetteer import get_gazetteer
from tests.conftest import ORS_URL

URL = reverse("routing:route-plan")


def coords(label):
    city, state = label.split(", ")
    p = get_gazetteer().lookup(city, state)
    return p.lat, p.lon


CHI, DEN, OMA = coords("Chicago, IL"), coords("Denver, CO"), coords("Omaha, NE")


@pytest.fixture
def chicago_denver(make_stations):
    # Stations on the straight line Chicago -> Denver (~915 mi); cheaper in the middle.
    spec = [
        (0.0, 3.60),
        (0.15, 3.40),
        (0.30, 3.10),
        (0.45, 3.30),
        (0.60, 2.95),
        (0.75, 3.50),
        (0.95, 3.70),
    ]
    return make_stations(CHI, DEN, spec)


def post(client, **body):
    return client.post(URL, body, content_type="application/json")


def test_happy_path_shape_and_fuel_balance(client, mock_ors, chicago_denver):
    res = post(client, start="Chicago, IL", finish="Denver, CO")
    assert res.status_code == 200, res.json()
    data = res.json()
    assert set(data) >= {
        "plan_id",
        "start",
        "stops",
        "finish",
        "route",
        "fuel_stops",
        "summary",
        "assumptions",
        "map_url",
        "meta",
    }
    assert data["route"]["geometry"]["type"] == "LineString"
    assert len(data["route"]["legs"]) == 1
    s = data["summary"]
    assert s["num_fuel_stops"] == len(data["fuel_stops"]) >= 2
    # Empty tank: everything driven is bought, nothing left at arrival.
    assert s["total_gallons"] == pytest.approx(data["route"]["distance_miles"] / 10, abs=0.1)
    assert s["total_cost"] == pytest.approx(sum(f["cost"] for f in data["fuel_stops"]), abs=0.05)
    assert s["fuel_at_arrival_pct"] == 0
    first = data["fuel_stops"][0]
    assert {
        "name",
        "address",
        "lat",
        "lon",
        "mile_marker",
        "price_per_gallon",
        "gallons",
        "cost",
        "fuel_on_arrival_pct",
        "off_route_miles",
    } <= set(first)
    assert data["meta"] == {**data["meta"], "routing_api_calls": 1, "cache_hit": False}
    assert data["map_url"].startswith("http://testserver/map/")


def test_cheaper_stations_are_preferred(client, mock_ors, chicago_denver):
    data = post(client, start="Chicago, IL", finish="Denver, CO").json()
    prices = {f["price_per_gallon"] for f in data["fuel_stops"]}
    assert 2.95 in prices and 3.7 not in prices


def test_full_tank_short_trip_costs_nothing(client, mock_ors, make_stations):
    make_stations(CHI, OMA, [(0.5, 3.0)])
    data = post(client, start="Chicago, IL", finish="Omaha, NE", current_fuel_pct=100).json()
    assert data["fuel_stops"] == []
    assert data["summary"]["total_cost"] == 0
    assert data["summary"]["avg_price_per_gallon"] is None
    assert data["summary"]["fuel_at_arrival_pct"] > 0


def test_fuel_level_changes_the_plan(client, mock_ors, chicago_denver):
    empty = post(client, start="Chicago, IL", finish="Denver, CO").json()
    half = post(client, start="Chicago, IL", finish="Denver, CO", current_fuel_pct=50).json()
    assert half["summary"]["total_cost"] < empty["summary"]["total_cost"]
    assert half["summary"]["starting_fuel_pct"] == 50
    assert half["fuel_stops"][0]["fuel_on_arrival_pct"] > 0


def test_multi_stop_is_one_routing_call(client, mock_ors, make_stations):
    make_stations(CHI, OMA, [(0.0, 3.2), (0.5, 3.0)], start_id=1)
    make_stations(OMA, DEN, [(0.1, 3.1), (0.6, 3.3)], start_id=100)
    data = post(client, start="Chicago, IL", stops=["Omaha, NE"], finish="Denver, CO").json()
    assert len(mock_ors.calls) == 1
    assert [leg["to"] for leg in data["route"]["legs"]] == ["Omaha, NE", "Denver, CO"]
    assert data["stops"][0]["order"] == 1
    assert 0 < data["stops"][0]["mile_marker"] < data["route"]["distance_miles"]


def test_coordinates_input(client, mock_ors, chicago_denver):
    res = post(client, start={"lat": CHI[0], "lon": CHI[1]}, finish=f"{DEN[0]},{DEN[1]}")
    assert res.status_code == 200
    assert res.json()["start"]["label"] == "Chicago, IL"


def test_get_matches_post(client, mock_ors, make_stations):
    make_stations(CHI, OMA, [(0.0, 3.2), (0.5, 3.0)], start_id=1)
    make_stations(OMA, DEN, [(0.1, 3.1), (0.6, 3.3)], start_id=100)
    got = client.get(
        URL,
        {
            "start": "Chicago, IL",
            "finish": "Denver, CO",
            "current_fuel_pct": 20,
            "stops": "Omaha, NE| ",
        },
    )
    posted = post(
        client, start="Chicago, IL", finish="Denver, CO", current_fuel_pct=20, stops=["Omaha, NE"]
    )
    assert got.status_code == posted.status_code == 200
    assert got.json()["summary"] == posted.json()["summary"]


def test_second_request_is_cached_and_makes_no_queries(
    client, mock_ors, chicago_denver, django_assert_num_queries
):
    post(client, start="Chicago, IL", finish="Denver, CO")
    station_index.get_index()  # warm
    with django_assert_num_queries(0):
        data = post(client, start="Chicago, IL", finish="Denver, CO").json()
    assert data["meta"]["cache_hit"] is True
    assert data["meta"]["routing_api_calls"] == 0
    assert data["meta"]["db_queries"] == 0
    assert len(mock_ors.calls) == 1


def test_first_request_loads_index_with_one_query(client, mock_ors, chicago_denver):
    assert post(client, start="Chicago, IL", finish="Denver, CO").json()["meta"]["db_queries"] == 1


@pytest.mark.parametrize(
    "body,field",
    [
        ({"start": "Atlantis, ZZ", "finish": "Denver, CO"}, "start"),
        ({"start": "Chicago, IL"}, "finish"),
        ({"start": "Chicago, IL", "finish": "Denver, CO", "stops": ["Omaha, NE"] * 11}, "stops"),
        ({"start": "Chicago, IL", "finish": "Denver, CO", "stops": ["Paris, FR"]}, "stops"),
        (
            {"start": "Chicago, IL", "finish": "Denver, CO", "current_fuel_pct": 150},
            "current_fuel_pct",
        ),
        (
            {"start": "Chicago, IL", "finish": "Denver, CO", "current_fuel_pct": "abc"},
            "current_fuel_pct",
        ),
        ({"start": "Chicago, IL", "finish": "Denver, CO", "corridor_miles": 0}, "corridor_miles"),
        ({"start": "48.85,2.35", "finish": "Denver, CO"}, "start"),
    ],
)
def test_validation_errors(client, body, field):
    res = client.post(URL, body, content_type="application/json")
    assert res.status_code == 400
    data = res.json()
    assert data["error"] == "invalid_request" and field in data["detail"]


def test_same_consecutive_points(client, mock_ors, chicago_denver):
    res = post(client, start="Chicago, IL", stops=["Chicago, IL"], finish="Denver, CO")
    assert res.status_code == 400 and res.json()["error"] == "invalid_location"


def test_infeasible_route_is_422(client, mock_ors, make_stations):
    make_stations(CHI, DEN, [(0.0, 3.0), (0.9, 3.0)])  # ~820 mi gap
    res = post(client, start="Chicago, IL", finish="Denver, CO")
    assert res.status_code == 422
    assert res.json()["error"] == "no_feasible_plan" and res.json()["mile"] == 0.0


@pytest.mark.django_db
def test_no_station_data_is_503(client, mock_ors):
    assert FuelStation.objects.count() == 0
    res = post(client, start="Chicago, IL", finish="Denver, CO")
    assert res.status_code == 503 and res.json()["error"] == "station_data_missing"


def test_routing_failures(client, chicago_denver, settings):
    with responses.RequestsMock() as rsps:
        rsps.post(ORS_URL, status=500, json={})
        assert post(client, start="Chicago, IL", finish="Denver, CO").status_code == 502
    with responses.RequestsMock() as rsps:
        rsps.post(
            ORS_URL,
            status=404,
            json={"error": {"code": 2009, "message": "Route could not be found"}},
        )
        res = post(client, start="Chicago, IL", finish="Denver, CO")
        assert res.status_code == 422 and res.json()["error"] == "route_not_found"
    settings.ORS_API_KEY = ""
    assert post(client, start="Chicago, IL", finish="Denver, CO").status_code == 503


def test_stop_cost_default_and_effect(client, mock_ors, make_stations):
    # A slightly cheaper station 10% further on: worth a top-up only when stops are free.
    make_stations(CHI, DEN, [(0.0, 3.10), (0.02, 3.09), (0.5, 3.20)])
    default = post(client, start="Chicago, IL", finish="Denver, CO").json()
    free_stops = post(client, start="Chicago, IL", finish="Denver, CO", stop_cost=0).json()
    assert default["summary"]["stop_cost"] == 15
    assert free_stops["summary"]["num_fuel_stops"] > default["summary"]["num_fuel_stops"]
    assert free_stops["summary"]["total_cost"] <= default["summary"]["total_cost"]


@pytest.mark.parametrize("value", [-1, 501, "x"])
def test_stop_cost_validation(client, value):
    res = post(client, start="Chicago, IL", finish="Denver, CO", stop_cost=value)
    assert res.status_code == 400 and "stop_cost" in res.json()["detail"]
