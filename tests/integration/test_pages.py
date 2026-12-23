import re

import pytest
from django.conf import settings
from django.urls import reverse

from tests.integration.test_api import CHI, DEN


@pytest.mark.django_db
def test_planner_page_renders_without_queries(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        res = client.get(reverse("routing:planner"))
    html = res.content.decode()
    assert res.status_code == 200
    assert (
        'id="plan-form"' in html
        and 'id="map"' in html
        and "planner.js" in html
        and "map.js" in html
    )


def test_planner_js_only_calls_the_public_api():
    js = (settings.BASE_DIR / "routing/static/routing/planner.js").read_text()
    urls = re.findall(r"fetch\(\s*[`'\"]([^`'\"]+)", js)
    assert urls and all(u.startswith("/api/v1/") for u in urls)


def test_map_page_for_a_plan(client, mock_ors, make_stations, django_assert_num_queries):
    make_stations(CHI, DEN, [(0.0, 3.0), (0.4, 3.1), (0.8, 3.2)])
    plan = client.post(
        reverse("routing:route-plan"),
        {"start": "Chicago, IL", "finish": "Denver, CO"},
        content_type="application/json",
    ).json()
    with django_assert_num_queries(0):
        res = client.get(reverse("routing:map", args=[plan["plan_id"]]))
    assert res.status_code == 200
    html = res.content.decode()
    assert 'id="plan-data"' in html and plan["plan_id"] in html
    assert len(mock_ors.calls) == 1


@pytest.mark.django_db
def test_unknown_plan_is_404(client):
    assert client.get(reverse("routing:map", args=["nope"])).status_code == 404


@pytest.mark.django_db
class TestPlaces:
    url = reverse("routing:places")

    def test_search(self, client, django_assert_num_queries):
        with django_assert_num_queries(0):
            res = client.get(self.url, {"q": "chicag"})
        labels = [r["label"] for r in res.json()["results"]]
        assert labels[0] == "Chicago, IL" and all("lat" in r for r in res.json()["results"])

    def test_limit_is_capped(self, client):
        assert len(client.get(self.url, {"q": "sa", "limit": 500}).json()["results"]) == 20
        assert len(client.get(self.url, {"q": "sa", "limit": 3}).json()["results"]) == 3

    @pytest.mark.parametrize("params", [{"q": "c"}, {}, {"q": "chi", "limit": "abc"}])
    def test_bad_requests(self, client, params):
        assert client.get(self.url, params).status_code == 400


class TestNearest:
    url = reverse("routing:places-nearest")

    def test_us_point(self, client):
        res = client.get(self.url, {"lat": 41.8858, "lon": -87.6181})
        assert res.status_code == 200 and res.json()["label"] == "Chicago, IL"

    @pytest.mark.parametrize("params", [{"lat": 48.85, "lon": 2.35}, {"lat": "x", "lon": 1}, {}])
    def test_rejected(self, client, params):
        assert client.get(self.url, params).status_code == 400


def test_health_ok_without_queries_once_warm(client, make_stations, django_assert_num_queries):
    make_stations(CHI, DEN, [(0.0, 3.0), (0.5, 3.1)])
    assert client.get(reverse("routing:health")).json() == {"status": "ok", "stations": 2}
    with django_assert_num_queries(0):
        assert client.get(reverse("routing:health")).status_code == 200


@pytest.mark.django_db
def test_health_unavailable_without_stations(client):
    res = client.get(reverse("routing:health"))
    assert res.status_code == 503 and res.json()["status"] == "unavailable"
