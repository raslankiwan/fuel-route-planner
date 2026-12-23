"""Pre-load the station index and city list so the first request is fast."""

from django.core.management.base import BaseCommand

from routing.services.gazetteer import get_gazetteer
from routing.services.station_index import get_index


class Command(BaseCommand):
    help = "Load the in-memory station index and city list."

    def handle(self, *args, **opts):
        stations = get_index()
        cities = get_gazetteer()
        self.stdout.write(
            self.style.SUCCESS(
                f"Index ready: {len(stations)} stations, {len(cities.places)} cities."
            )
        )
