# Fuel Route Planner

**Live demo:** https://fuel-route-planner-eight.vercel.app (planner page) ·
[health](https://fuel-route-planner-eight.vercel.app/healthz) ·
[example plan](https://fuel-route-planner-eight.vercel.app/api/v1/route-plan/?start=Chicago,%20IL&finish=Denver,%20CO)

[![CI](https://github.com/raslankiwan/fuel-route-planner/actions/workflows/ci.yml/badge.svg)](https://github.com/raslankiwan/fuel-route-planner/actions/workflows/ci.yml)

A Django API that plans a truck route between US locations and picks where to refuel so the
trip costs as little as possible. Vehicle: 500-mile range, 10 mpg (50-gallon tank). Fuel prices
come from the provided price file (6,626 US truck stops).

- **One routing call per request** (OpenRouteService), even with intermediate stops; **zero** when
  the route is cached.
- **Zero database queries per request**: stations live in an in-memory index loaded with one query.
- **Exact optimizer**: minimises fuel cost plus a configurable cost per stop, verified against a
  brute-force solver on hundreds of random cases.
- **Planner page** at `/` to try it in a browser, plus a Postman collection.

## Quick start

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                      # install
cp .env.example .env         # then set ORS_API_KEY (free key: account.heigit.org)
make load                    # create the SQLite database and load the stations
make run                     # http://127.0.0.1:8000
make test                    # 116 tests, ~99% coverage (CI fails under 95%)
```

Open http://127.0.0.1:8000 for the planner page, or import
`postman/fuel-route-planner.postman_collection.json` (its `base_url` variable points at the live
deployment; set it to `http://127.0.0.1:8000` for a local run).

### With Docker

```bash
cp .env.example .env         # set ORS_API_KEY
docker compose up --build    # web + Postgres 17 + Redis 7, http://localhost:8000
```

- **Multi-stage image**: dependencies resolved with `uv` from the lockfile in a builder stage; the
  runtime stage is `python:3.13-slim` with only the virtualenv and the app, running as a non-root
  user under Gunicorn (gthread workers).
- **First start** runs migrations and loads the 6,626 stations (`load_stations --if-empty`), so the
  stack works with no manual steps.
- **Redis** is the shared cache, so all Gunicorn workers reuse cached routes and see data reloads.
  Each worker pre-loads the station index before taking traffic.
- **Health**: `GET /healthz` (used by the Docker `HEALTHCHECK` and `docker compose up --wait`).
- **Static files** are served by WhiteNoise with `DEBUG` off. Set `DJANGO_SECURE_SSL=1` behind an
  HTTPS proxy to turn on HTTPS redirects and HSTS, and set your own `DJANGO_SECRET_KEY`.
- CI builds the image, starts the full stack and smoke-tests it on every push.

Make targets: `make up`, `make down`, `make logs`, `make docker-test`.

### On Vercel

The app runs as a Vercel Function with Vercel's zero-config Django support
(`[tool.vercel]` in `pyproject.toml`, `vercel.json`).

1. Import the repo in Vercel (New Project). No build settings to change.
2. Add environment variables: `ORS_API_KEY`, `DJANGO_SECRET_KEY` (long random string) and
   `DJANGO_SECURE_SSL=1`.
3. Deploy.

No database is needed: on Vercel the station index loads from `data/stations_geocoded.csv`
(the request path only reads station data). To use Postgres instead, add Neon in the
project's **Storage** tab (sets `DATABASE_URL`); the build step (`vercel_build.py`) then runs
migrations and loads the stations. Adding **Upstash Redis** (sets `REDIS_URL`/`KV_URL`) shares the
route and plan cache across instances.

On Vercel, `DEBUG` defaults to off and `ALLOWED_HOSTS` to `.vercel.app` (set
`DJANGO_ALLOWED_HOSTS` for a custom domain). Without Redis each instance keeps its own cache, so a
`map_url` can occasionally miss.

## API

### `POST /api/v1/route-plan/`

```json
{
  "start": "Chicago, IL",
  "stops": ["Omaha, NE"],
  "finish": "Denver, CO",
  "current_fuel_pct": 40,
  "corridor_miles": 10,
  "stop_cost": 15
}
```

| Field | Required | Default | Notes |
|---|---|---|---|
| `start`, `finish` | yes | | `"City, ST"`, `"lat,lon"` or `{"lat": .., "lon": ..}`; must be in the USA |
| `stops` | no | `[]` | Up to 10 intermediate stops, in order |
| `current_fuel_pct` | no | `0` | Fuel in the tank at the start, 0–100 |
| `corridor_miles` | no | `10` | How far from the route a station may be, 1–25 |
| `stop_cost` | no | `15` | Dollars charged per fuel stop when choosing stops (driver time), 0–500. `0` = cheapest fuel regardless of the number of stops |

The same parameters work as a `GET` query string; `stops` is `|`-separated
(`?start=Chicago, IL&finish=Denver, CO&stops=Omaha, NE`).

Response (abridged):

```json
{
  "route": { "distance_miles": 1003.4, "duration_hours": 14.6, "legs": [...],
             "geometry": { "type": "LineString", "coordinates": [[-87.62, 41.88], ...] } },
  "fuel_stops": [
    { "order": 1, "name": "PILOT #123", "city": "Joliet", "state": "IL", "lat": 41.52, "lon": -88.08,
      "mile_marker": 42.1, "off_route_miles": 1.8, "fuel_on_arrival_pct": 31.6,
      "price_per_gallon": 3.199, "gallons": 34.2, "cost": 109.4 }
  ],
  "summary": { "total_gallons": 80.34, "total_cost": 261.2, "num_fuel_stops": 2, "fuel_at_arrival_pct": 0.0, ... },
  "assumptions": [...],
  "map_url": "http://127.0.0.1:8000/map/<plan_id>/",
  "meta": { "routing_api_calls": 1, "cache_hit": false, "db_queries": 0, "elapsed_ms": 412.3 }
}
```

`total_cost` is the money spent on fuel during the trip. `map_url` opens the route and stops on a
map (no further routing calls).

Errors: `400` invalid input (field-level messages), `422` no feasible plan (e.g. a stretch longer
than 500 miles without a station, with the mile where it fails) or no drivable route, `502` routing
provider failure, `503` routing key or station data missing.

### Other endpoints

- `GET /api/v1/places/?q=san an&limit=10`: city autocomplete (offline).
- `GET /api/v1/places/nearest/?lat=..&lon=..`: nearest US city, used to label map clicks.
- `GET /map/<plan_id>/`: map of a plan from the last 24 hours.
- `GET /`: planner page.
- `GET /healthz`: health check (station index loaded).

## How it works

```
request
 → validate and resolve locations offline (city list, no API call)
 → route: 1 OpenRouteService call with all points as waypoints (cached 24 h)
 → mile markers along the route, densified to ≤ 1 mile spacing (NumPy)
 → stations within the corridor: bounding-box filter, then a KD-tree (SciPy)
 → optimizer: cheapest fuel + stop cost
 → response + plan cached for the map page
```

| Module | Role |
|---|---|
| `routing/services/geocoding.py`, `gazetteer.py` | `"City, ST"` / coordinates → point, offline; rejects points outside the USA |
| `routing/services/ors_client.py` | The single routing call, error mapping, caching |
| `routing/services/station_index.py` | Stations as NumPy arrays, loaded with one query, rebuilt when data changes |
| `routing/services/corridor.py` | Stations near the route and their mile markers |
| `routing/services/optimizer.py` | Fuel-stop optimizer (pure Python, no Django) |
| `routing/services/planner.py` | Orchestration and response |

### The optimizer

The route is a line from mile 0 to the finish, with stations at mile markers. The optimizer
minimises **fuel cost + `stop_cost` × number of stops**.

Without a stop cost, the cheapest plan is often impractical: on New York → Los Angeles it made 16
stops, some buying under a gallon to save fractions of a cent. With the default $15 per stop it
makes 7 stops and the fuel bill rises by under 1%.

It uses the structure proved by Khuller, Malekian and Mestre ("To fill or not to fill", 2007): for
a given sequence of stops, it is optimal at each stop to **buy just enough to reach the next stop
if that one is not more expensive, and otherwise fill the tank**. So the fuel on arrival at any
stop can only take a few values, and a dynamic program over (station, fuel on arrival) is exact.
Only stations within one tank of each other are connected, and dominated states are pruned, so a
cross-country plan takes about 10–80 ms.

`tests/unit/test_optimizer.py` compares it with an exhaustive solver on 300 random instances
(Hypothesis), including different stop costs and starting fuel levels.

## Data

`data/fuel-prices.csv` (provided) has no coordinates, so `prepare_stations` builds
`data/stations_geocoded.csv` once, offline:

- Drops the 620 Canadian rows (the task is USA only).
- Deduplicates by OPIS ID (6,626 unique US stations; 487 IDs had more than one price), keeping the
  **lowest** price.
- Geocodes each station to its **city centre** using `data/us_cities.csv`
  ([kelvins/US-Cities-Database](https://github.com/kelvins/US-Cities-Database), MIT). 99.8% match
  exactly; the 6 remaining cities are in `data/city_overrides.csv`.

```bash
uv run python manage.py prepare_stations   # rebuild the geocoded file (already committed)
uv run python manage.py load_stations      # bulk insert in one transaction, bump the data version
uv run python manage.py warm_index         # optional: pre-load the index before serving
```

## Performance

- Routing: 1 HTTP call per new route, sent with all waypoints; `requests.Session` with a timeout;
  no turn-by-turn instructions requested. Cached by rounded, ordered coordinates.
- Database: 0 queries on the request path (asserted in tests). The index loads with one
  `values_list` query and refreshes when `load_stations` bumps the version key.
- Compute: vectorised NumPy and a KD-tree; the returned geometry is thinned to ~0.2-mile spacing.
- Measured locally (routing call mocked): New York → Los Angeles plans in about 10 ms with a
  10-mile corridor and about 80 ms with 25 miles. A real request adds the OpenRouteService call.

## Assumptions and limitations

- Tank starts empty unless `current_fuel_pct` is given; starting fuel isn't charged.
- Station position is its city centre (the file has no coordinates), so `off_route_miles` is
  approximate. Detour distance isn't added to the fuel used.
- Duplicate station IDs use the lowest listed price.
- Locations must be in the USA (city list plus a 30-mile distance check).
- Default routing profile is `driving-car`; set `ORS_PROFILE=driving-hgv` for truck routing.

**Next steps:** Canada support (prices there look like USD per gallon, but the file doesn't say),
exact station coordinates, charging detour distance, Redis for a shared cache, PostGIS.

## Tests

```bash
make test    # pytest + coverage, fails under 95%
make lint    # ruff
```

Unit tests cover the optimizer (including the brute-force comparison), geometry, the city list,
geocoding, the routing client (all error paths, mocked with `responses`), the corridor search and
the station index. Integration tests cover the API, the pages and the management commands. The
routing API is never called in tests. GitHub Actions runs lint and tests on every push.

---

Built with Claude Code as a pair programmer; design decisions and review are mine.
