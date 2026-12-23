"""Vercel build step.

Without DATABASE_URL the app reads stations from data/stations_geocoded.csv and needs no
database, so there is nothing to do. With DATABASE_URL (e.g. Neon) it creates the tables and
loads the stations once; `load_stations --if-empty` keeps redeploys fast.
"""

import os
import sys


def main() -> int:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    from django.core.management import call_command

    django.setup()
    if not os.environ.get("DATABASE_URL"):
        print("No DATABASE_URL: stations will be read from data/stations_geocoded.csv.")
        return 0
    call_command("migrate", interactive=False)
    call_command("load_stations", if_empty=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
