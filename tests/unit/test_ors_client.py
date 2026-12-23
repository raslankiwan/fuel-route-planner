import json

import pytest
import requests
import responses

from routing.services import ors_client
from routing.services.errors import RouteNotFound, RoutingNotConfigured, RoutingProviderError
from tests.conftest import ORS_URL, straight_route

A, B, C = (41.88, -87.63), (41.26, -95.94), (39.74, -104.99)


@responses.activate
def test_single_call_with_all_waypoints_and_parsed_legs():
    responses.post(ORS_URL, json=straight_route([A, B, C]))
    route, hit = ors_client.get_route([A, B, C])
    assert hit is False
    assert len(responses.calls) == 1
    body = json.loads(responses.calls[0].request.body)
    assert body["coordinates"] == [[A[1], A[0]], [B[1], B[0]], [C[1], C[0]]]
    assert body["instructions"] is False
    assert responses.calls[0].request.headers["Authorization"] == "test-key"
    assert len(route.legs) == 2
    assert route.distance_miles == pytest.approx(sum(leg["distance_miles"] for leg in route.legs))
    assert route.latlon[0].tolist() == pytest.approx(list(A))
    assert route.waypoint_indices[0] == 0 and route.waypoint_indices[-1] == len(route.latlon) - 1


@responses.activate
def test_cache_hit_makes_no_call_and_order_matters():
    responses.post(ORS_URL, json=straight_route([A, B, C]))
    ors_client.get_route([A, B, C])
    route, hit = ors_client.get_route([A, B, C])
    assert hit is True and len(responses.calls) == 1
    assert route.latlon.shape[1] == 2
    assert ors_client.cache_key([A, B, C], "p") != ors_client.cache_key([A, C, B], "p")


@responses.activate
def test_summary_missing_falls_back_to_segments():
    payload = straight_route([A, C])
    del payload["features"][0]["properties"]["summary"]
    responses.post(ORS_URL, json=payload)
    route, _ = ors_client.get_route([A, C])
    assert route.distance_miles > 900


def test_missing_key(settings):
    settings.ORS_API_KEY = ""
    with pytest.raises(RoutingNotConfigured):
        ors_client.get_route([A, C])


@pytest.mark.parametrize(
    "status,body,error",
    [
        (404, {"error": {"code": 2009, "message": "Route could not be found"}}, RouteNotFound),
        (400, {"error": {"code": 2004, "message": "Distance limit exceeded"}}, RouteNotFound),
        (401, {"error": "bad key"}, RoutingNotConfigured),
        (403, "not json", RoutingNotConfigured),
        (429, {}, RoutingProviderError),
        (500, {}, RoutingProviderError),
    ],
)
@responses.activate
def test_provider_errors(status, body, error):
    if isinstance(body, dict):
        responses.post(ORS_URL, json=body, status=status)
    else:
        responses.post(ORS_URL, body=body, status=status)
    with pytest.raises(error):
        ors_client.get_route([A, C])


@pytest.mark.parametrize("exc", [requests.Timeout(), requests.ConnectionError()])
@responses.activate
def test_network_errors(exc):
    responses.post(ORS_URL, body=exc)
    with pytest.raises(RoutingProviderError):
        ors_client.get_route([A, C])


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        {"features": []},
        {
            "features": [
                {"geometry": {"coordinates": [[1, 2]]}, "properties": {"way_points": [0, 0]}}
            ]
        },
    ],
)
@responses.activate
def test_malformed_responses(payload):
    if isinstance(payload, dict):
        responses.post(ORS_URL, json=payload)
    else:
        responses.post(ORS_URL, body=payload, status=200)
    with pytest.raises(RoutingProviderError):
        ors_client.get_route([A, C])


@responses.activate
def test_waypoint_count_mismatch_is_rejected():
    responses.post(ORS_URL, json=straight_route([A, C]))
    with pytest.raises(RoutingProviderError):
        ors_client.get_route([A, B, C])


@responses.activate
def test_legs_computed_when_segments_are_missing():
    # Real ORS responses omit `segments` when instructions=false.
    payload = straight_route([A, B, C])
    del payload["features"][0]["properties"]["segments"]
    responses.post(ORS_URL, json=payload)
    route, _ = ors_client.get_route([A, B, C])
    assert len(route.legs) == 2
    assert sum(leg["distance_miles"] for leg in route.legs) == pytest.approx(route.distance_miles)
    assert sum(leg["duration_hours"] for leg in route.legs) == pytest.approx(route.duration_hours)
    assert (
        route.legs[0]["distance_miles"] < route.legs[1]["distance_miles"]
    )  # Chicago-Omaha is shorter
