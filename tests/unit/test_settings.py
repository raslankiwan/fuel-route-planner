import pytest

from config.settings import database_config


@pytest.mark.parametrize("url", [None, ""])
def test_empty_database_url_falls_back_to_sqlite(url):
    assert database_config(url)["ENGINE"] == "django.db.backends.sqlite3"


def test_postgres_url():
    cfg = database_config("postgres://fuel:pw@db:5432/fuel")
    assert cfg["ENGINE"] == "django.db.backends.postgresql"
    assert cfg["HOST"] == "db" and cfg["NAME"] == "fuel"


def test_referrer_policy_allows_map_tiles(client):
    res = client.get("/api/v1/places/?q=chicago")
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
