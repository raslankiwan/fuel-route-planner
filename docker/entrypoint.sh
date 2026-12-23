#!/bin/sh
# Prepare the database, then hand over to the main process (gunicorn by default).
set -e
python manage.py migrate --noinput
python manage.py load_stations --if-empty
exec "$@"
