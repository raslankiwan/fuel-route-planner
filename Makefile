.PHONY: install data load run test lint format up down logs docker-test

install:        ## Install dependencies (creates .venv)
	uv sync

data:           ## Rebuild data/stations_geocoded.csv from the raw price file
	uv run python manage.py prepare_stations

load:           ## Create the database and load the stations
	uv run python manage.py migrate
	uv run python manage.py load_stations

run:            ## Start the dev server on http://127.0.0.1:8000
	uv run python manage.py runserver

test:           ## Tests with coverage (fails under 95%)
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

# ---- Docker ----
up:             ## Build and start web + Postgres + Redis on http://localhost:8000
	docker compose up --build -d --wait
	@echo "Ready: http://localhost:8000"

down:
	docker compose down

logs:
	docker compose logs -f web

docker-test:    ## Run the test suite inside a container (uses the builder stage + dev deps)
	docker build --target builder -t fuel-route-planner:builder .
	docker run --rm -v "$(PWD)/tests:/app/tests" fuel-route-planner:builder \
		sh -c "uv sync --locked && uv run pytest"
