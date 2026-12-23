"""Load the geocoded stations into the database in one transaction, then refresh the index."""

import csv
import uuid
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from routing.models import FuelStation
from routing.services.station_index import VERSION_KEY, reset_index

BATCH_SIZE = 1000


class Command(BaseCommand):
    help = "Replace all fuel stations with the rows from data/stations_geocoded.csv."

    def add_arguments(self, parser):
        parser.add_argument("--input", default=str(settings.STATIONS_CSV))
        parser.add_argument(
            "--if-empty",
            action="store_true",
            help="Do nothing if stations are already loaded (used on container start).",
        )

    def handle(self, *args, **opts):
        if opts["if_empty"] and FuelStation.objects.exists():
            self.stdout.write("Stations already loaded; skipping.")
            return
        src = Path(opts["input"])
        if not src.exists():
            raise CommandError(f"{src} not found. Run `python manage.py prepare_stations` first.")
        with open(src, newline="", encoding="utf-8") as f:
            try:
                stations = [
                    FuelStation(
                        opis_id=int(r["opis_id"]),
                        name=r["name"],
                        address=r["address"],
                        city=r["city"],
                        state=r["state"],
                        rack_id=int(r["rack_id"]),
                        price=r["price"],
                        lat=float(r["lat"]),
                        lon=float(r["lon"]),
                    )
                    for r in csv.DictReader(f)
                ]
            except (KeyError, ValueError) as exc:
                raise CommandError(f"Invalid row in {src}: {exc}") from exc

        with transaction.atomic():
            FuelStation.objects.all().delete()
            FuelStation.objects.bulk_create(stations, batch_size=BATCH_SIZE)

        # New data version: every process rebuilds its in-memory index on next use.
        cache.set(VERSION_KEY, uuid.uuid4().hex, None)
        reset_index()
        self.stdout.write(self.style.SUCCESS(f"Loaded {len(stations)} fuel stations."))
