import json
from pathlib import Path

import requests
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from locator.models import ServicePlace
from locator.osm_places import KARNATAKA_QUERY, clean_places

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
OSM_FILE = DATA_DIR / "karnataka_osm.json"
OFFICIAL_FILE = DATA_DIR / "karnataka_official.json"
# A real download has several hundred places. Far fewer means the server
# answered with a partial result, which must not replace the good list.
MIN_EXPECTED_PLACES = 200


class Command(BaseCommand):
    help = "Loads the saved Karnataka farm services used by Nearby Services. Safe to run again."

    def add_arguments(self, parser):
        parser.add_argument(
            "--download", action="store_true",
            help="First fetch a fresh list from OpenStreetMap and update the saved file.",
        )

    def handle(self, *args, **options):
        if options["download"]:
            self._download()
        counts = {
            source.label: self._load(path, source)
            for path, source in (
                (OSM_FILE, ServicePlace.Source.OSM),
                (OFFICIAL_FILE, ServicePlace.Source.OFFICIAL),
            )
        }
        self.stdout.write(self.style.SUCCESS(f"Saved farm services loaded: {counts}"))

    def _download(self):
        from locator.views import _HEADERS, OVERPASS_URLS

        for url in OVERPASS_URLS:
            try:
                response = requests.post(url, data={"data": KARNATAKA_QUERY}, headers=_HEADERS, timeout=60)
                response.raise_for_status()
                data = response.json()
            except (requests.RequestException, ValueError) as exc:
                self.stderr.write(f"{url}: {type(exc).__name__}, trying the next server.")
                continue
            places = clean_places(data.get("elements", []))
            if len(places) < MIN_EXPECTED_PLACES:
                self.stderr.write(f"{url}: only {len(places)} places, trying the next server.")
                continue
            content = {
                "credit": "© OpenStreetMap contributors, ODbL 1.0, https://www.openstreetmap.org/copyright",
                "data_from": data.get("osm3s", {}).get("timestamp_osm_base", ""),
                "places": places,
            }
            OSM_FILE.write_text(json.dumps(content, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            return
        raise CommandError("No OpenStreetMap server gave a full list. The saved file was not changed.")

    @transaction.atomic
    def _load(self, path, source):
        places = json.loads(path.read_text(encoding="utf-8"))["places"]
        ServicePlace.objects.bulk_create(
            [
                ServicePlace(
                    external_id=p["id"], name=p["name"], category=p["category"],
                    lat=p["lat"], lon=p["lon"], address=p["address"], source=source,
                )
                for p in places
            ],
            update_conflicts=True, unique_fields=["external_id"],
            update_fields=["name", "category", "lat", "lon", "address", "source"],
        )
        # Drop places that are no longer in the file.
        ServicePlace.objects.filter(source=source).exclude(external_id__in=[p["id"] for p in places]).delete()
        return len(places)
