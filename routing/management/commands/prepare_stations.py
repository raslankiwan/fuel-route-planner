"""Clean the raw price file and geocode every US station to its city (offline, one-time)."""

import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from routing.services.gazetteer import Gazetteer, normalize_city

US_STATES = set(
    [
        "AL",
        "AK",
        "AZ",
        "AR",
        "CA",
        "CO",
        "CT",
        "DE",
        "DC",
        "FL",
        "GA",
        "HI",
        "ID",
        "IL",
        "IN",
        "IA",
        "KS",
        "KY",
        "LA",
        "ME",
        "MD",
        "MA",
        "MI",
        "MN",
        "MS",
        "MO",
        "MT",
        "NE",
        "NV",
        "NH",
        "NJ",
        "NM",
        "NY",
        "NC",
        "ND",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VT",
        "VA",
        "WA",
        "WV",
        "WI",
        "WY",
    ]
)
OUTPUT_FIELDS = ["opis_id", "name", "address", "city", "state", "rack_id", "price", "lat", "lon"]


def load_overrides(path: Path) -> dict[tuple[str, str], tuple[float, float]]:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {
            (normalize_city(r["city"]), r["state"].strip().upper()): (
                float(r["lat"]),
                float(r["lon"]),
            )
            for r in csv.DictReader(f)
        }


class Command(BaseCommand):
    help = "Clean, dedupe and geocode the raw fuel price CSV into data/stations_geocoded.csv."

    def add_arguments(self, parser):
        parser.add_argument("--input", default=str(settings.RAW_PRICES_CSV))
        parser.add_argument("--output", default=str(settings.STATIONS_CSV))
        parser.add_argument("--gazetteer", default=str(settings.GAZETTEER_CSV))
        parser.add_argument("--overrides", default=str(settings.CITY_OVERRIDES_CSV))

    def handle(self, *args, **opts):
        src = Path(opts["input"])
        if not src.exists():
            raise CommandError(f"Input file not found: {src}")
        gazetteer = Gazetteer.from_csv(opts["gazetteer"])
        overrides = load_overrides(Path(opts["overrides"]))

        total = non_us = bad = 0
        best: dict[int, dict] = {}
        with open(src, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                total += 1
                state = row["State"].strip().upper()
                if state not in US_STATES:
                    non_us += 1
                    continue
                try:
                    opis_id = int(row["OPIS Truckstop ID"])
                    price = float(row["Retail Price"])
                    rack_id = int(row["Rack ID"])
                except (TypeError, ValueError):
                    bad += 1
                    continue
                if price <= 0:
                    bad += 1
                    continue
                current = best.get(opis_id)
                # Duplicate IDs: keep the lowest price (the pump a driver would choose).
                if current is None or price < current["price"]:
                    best[opis_id] = {
                        "opis_id": opis_id,
                        "name": row["Truckstop Name"].strip(),
                        "address": row["Address"].strip(),
                        "city": row["City"].strip(),
                        "state": state,
                        "rack_id": rack_id,
                        "price": price,
                    }

        out_rows, unmatched = [], set()
        for station in sorted(best.values(), key=lambda s: s["opis_id"]):
            place = gazetteer.lookup(station["city"], station["state"])
            if place is not None:
                lat, lon = place.lat, place.lon
            else:
                key = (normalize_city(station["city"]), station["state"])
                if key not in overrides:
                    unmatched.add(f"{station['city']}, {station['state']}")
                    continue
                lat, lon = overrides[key]
            out_rows.append({**station, "price": f"{station['price']:.4f}", "lat": lat, "lon": lon})

        with open(opts["output"], "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS)
            writer.writeheader()
            writer.writerows(out_rows)

        self.stdout.write(
            f"Read {total} rows: {non_us} outside the US, {bad} invalid, "
            f"{len(best)} unique US stations, {len(out_rows)} geocoded, "
            f"{len(unmatched)} cities unmatched."
        )
        if unmatched:
            self.stdout.write(
                "Unmatched cities (add them to city_overrides.csv): " + "; ".join(sorted(unmatched))
            )
        self.stdout.write(self.style.SUCCESS(f"Wrote {opts['output']}"))
