"""Settings for the fuel route planner. Everything environment-specific comes from env vars."""

import os
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
# Vercel sets VERCEL=1 in builds and functions; it uses project env vars, never a .env file.
ON_VERCEL = bool(os.environ.get("VERCEL"))
if not ON_VERCEL:
    load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(int(default))).lower() in {"1", "true", "yes", "on"}


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key")
DEBUG = env_bool("DJANGO_DEBUG", not ON_VERCEL)
ALLOWED_HOSTS = [
    h
    for h in os.environ.get("DJANGO_ALLOWED_HOSTS", ".vercel.app" if ON_VERCEL else "*").split(",")
    if h
]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "rest_framework",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# OpenStreetMap's tile servers require a Referer header; Django's default ("same-origin")
# would strip it from tile requests and get them blocked.
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# The API is stateless: no sessions, cookies or logins, so CSRF protection does not apply.
SILENCED_SYSTEM_CHECKS = ["security.W003"]

# HTTPS hardening for deployments behind a TLS-terminating proxy (off for local runs).
if env_bool("DJANGO_SECURE_SSL", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]


def database_config(url: str | None) -> dict:
    """DATABASE_URL if set and non-empty, otherwise the local SQLite file."""
    return dj_database_url.parse(
        url or f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
        conn_max_age=60,
        conn_health_checks=True,
    )


DATABASES = {"default": database_config(os.environ.get("DATABASE_URL"))}

# REDIS_URL (Docker, Upstash) or KV_URL (older Vercel KV / Upstash integrations).
_redis_url = os.environ.get("REDIS_URL") or os.environ.get("KV_URL") or None
CACHES = {
    "default": (
        {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": _redis_url}
        if _redis_url
        else {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "fuel-route-planner",
            "OPTIONS": {"MAX_ENTRIES": 2000},
        }
    )
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# WhiteNoise serves static files (planner page) when DEBUG is off, e.g. in Docker.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # On Vercel, collectstatic runs at build time and the CDN serves the files.
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if ON_VERCEL
        else "whitenoise.storage.CompressedStaticFilesStorage"
    },
}

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "UNAUTHENTICATED_USER": None,
}

# --- Routing provider (OpenRouteService, run by HeiGIT) ---
# api.openrouteservice.org was retired in 2026; the API now lives under api.heigit.org.
ORS_API_KEY = os.environ.get("ORS_API_KEY", "")
ORS_PROFILE = os.environ.get("ORS_PROFILE", "driving-car")
ORS_BASE_URL = os.environ.get("ORS_BASE_URL", "https://api.heigit.org/openrouteservice")
ORS_TIMEOUT_SECONDS = float(os.environ.get("ORS_TIMEOUT_SECONDS", "15"))
# Max distance (m) ORS may snap a point to the nearest road; city centroids can be off-road.
ORS_SNAP_RADIUS_METERS = int(os.environ.get("ORS_SNAP_RADIUS_METERS", "5000"))
ROUTE_CACHE_TTL_SECONDS = 24 * 3600
PLAN_CACHE_TTL_SECONDS = 24 * 3600

# --- Vehicle and planning ---
VEHICLE_MAX_RANGE_MILES = 500.0
VEHICLE_MPG = 10.0
DEFAULT_CORRIDOR_MILES = 10.0
MAX_CORRIDOR_MILES = 25.0
MAX_INTERMEDIATE_STOPS = 10
# Cost charged per fuel stop when choosing stops (about 15 minutes of driver time).
DEFAULT_STOP_COST = 15.0
MAX_STOP_COST = 500.0

# --- Data files ---
DATA_DIR = BASE_DIR / "data"
GAZETTEER_CSV = DATA_DIR / "us_cities.csv"
CITY_OVERRIDES_CSV = DATA_DIR / "city_overrides.csv"
RAW_PRICES_CSV = DATA_DIR / "fuel-prices.csv"
STATIONS_CSV = DATA_DIR / "stations_geocoded.csv"
# Where the in-memory station index loads from: "db" (FuelStation table) or "csv"
# (data/stations_geocoded.csv, read-only). Serverless deploys without a database use "csv".
STATIONS_SOURCE = os.environ.get(
    "STATIONS_SOURCE", "csv" if ON_VERCEL and not os.environ.get("DATABASE_URL") else "db"
)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"routing": {"handlers": ["console"], "level": "INFO"}},
}
