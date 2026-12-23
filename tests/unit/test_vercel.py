import importlib
from unittest import mock

import pytest

import vercel_build


def reload_settings(monkeypatch, **env):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    import config.settings as settings_module

    return importlib.reload(settings_module)


@pytest.fixture(autouse=True)
def _restore_settings():
    yield
    import config.settings as settings_module

    importlib.reload(settings_module)


def test_vercel_defaults(monkeypatch):
    monkeypatch.delenv("DJANGO_DEBUG", raising=False)
    monkeypatch.delenv("DJANGO_ALLOWED_HOSTS", raising=False)
    s = reload_settings(
        monkeypatch, VERCEL="1", KV_URL="rediss://default:pw@example.upstash.io:6379"
    )
    assert s.DEBUG is False
    assert s.ALLOWED_HOSTS == [".vercel.app"]
    assert s.STORAGES["staticfiles"]["BACKEND"].endswith("StaticFilesStorage")
    assert "whitenoise" not in s.STORAGES["staticfiles"]["BACKEND"]
    assert s.CACHES["default"]["LOCATION"].startswith("rediss://")


def test_local_defaults(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("DJANGO_DEBUG", raising=False)
    s = reload_settings(monkeypatch)
    assert s.DEBUG is True
    assert "whitenoise" in s.STORAGES["staticfiles"]["BACKEND"]


def test_build_requires_database_url(monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert vercel_build.main() == 1
    assert "DATABASE_URL" in capsys.readouterr().err


def test_build_migrates_and_loads(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@db:5432/fuel")
    with mock.patch("django.core.management.call_command") as call:
        assert vercel_build.main() == 0
    assert [c.args[0] for c in call.call_args_list] == ["migrate", "load_stations"]
    assert call.call_args_list[1].kwargs == {"if_empty": True}
