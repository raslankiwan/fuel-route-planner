"""Gunicorn settings for the container."""

import os

bind = "0.0.0.0:8000"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
worker_class = "gthread"
timeout = 30
graceful_timeout = 20
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"


def post_worker_init(worker):
    """Load the city list and station index before the worker takes traffic."""
    from routing.services.errors import StationDataMissing
    from routing.services.gazetteer import get_gazetteer
    from routing.services.station_index import get_index

    get_gazetteer()
    try:
        worker.log.info("Station index ready: %d stations", len(get_index()))
    except StationDataMissing:
        worker.log.warning("No stations loaded yet; the index will load on first request.")
