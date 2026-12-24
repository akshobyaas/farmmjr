"""
Testing/hardening pass -- locator app had no real test coverage. Covers
the Nominatim geocode + Overpass nearby-POI proxy (both mocked, no real
network call), its failure modes, and the 10-minute result cache.
"""
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch, Mock

import requests
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .management.commands import load_service_places
from .models import ServicePlace
from .osm_places import categorize, clean_places

User = get_user_model()


def make_user():
    return User.objects.create_user(
        username="farmer_ravi", email="ravi@example.com", password="FarmerPass#123",
        role=User.Role.FARMER,
    )


def mock_response(status_code=200, json_data=None):
    resp = Mock()
    resp.status_code = status_code
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


NOMINATIM_HIT = [{"lat": "12.90", "lon": "74.85"}]
OVERPASS_HIT = {
    "elements": [
        {
            "id": 1,
            "lat": 12.905,
            "lon": 74.855,
            "tags": {"shop": "agrarian", "name": "Ravi Agri Supplies", "addr:street": "Main Road"},
        },
        {
            # Missing lat/lon -- should be skipped rather than crash.
            "id": 2,
            "tags": {"shop": "farm"},
        },
    ]
}


class NearbyServicesViewTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user()
        self.url = reverse("locator-nearby")

    def test_unauthenticated_request_is_rejected(self):
        response = self.client.get(self.url, {"place": "Puttur"})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_missing_location_params_is_a_400(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_lat_lon_is_a_400(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(self.url, {"lat": "not-a-number", "lon": "74.8"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    @patch("locator.views.requests.post")
    @patch("locator.views.requests.get")
    def test_successful_search_by_place_name_geocodes_then_finds_pois(self, mock_get, mock_post):
        mock_get.return_value = mock_response(200, NOMINATIM_HIT)
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"place": "Puttur, Dakshina Kannada"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)  # the malformed element was skipped
        self.assertEqual(response.data["results"][0]["name"], "Ravi Agri Supplies")
        self.assertIn("distance_km", response.data["results"][0])

    @patch("locator.views.requests.post")
    @patch("locator.views.requests.get")
    def test_same_named_town_prefers_the_karnataka_one(self, mock_get, mock_post):
        # Real case: Nominatim's first "Puttur" is in Andhra Pradesh; the
        # Dakshina Kannada one came second, so the app searched the wrong
        # state and told the farmer nothing was nearby.
        mock_get.return_value = mock_response(200, [
            {"lat": "13.44", "lon": "79.55"},  # Puttur, Andhra Pradesh
            {"lat": "12.76", "lon": "75.20"},  # Puttur, Karnataka
        ])
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"place": "Puttur"})

        self.assertEqual(response.data["origin"], {"lat": 12.76, "lon": 75.2})
        params = mock_get.call_args.kwargs["params"]
        self.assertIn("viewbox", params)  # also asks Nominatim to rank Karnataka first

    @patch("locator.views.requests.post")
    @patch("locator.views.requests.get")
    def test_town_is_preferred_over_the_district_of_the_same_name(self, mock_get, mock_post):
        # Real case: "Udupi" returns the district first. Its centre is about
        # 25 km from the town, outside the 15 km search, so nothing was found.
        mock_get.return_value = mock_response(200, [
            {"lat": "13.53", "lon": "74.87", "addresstype": "state_district"},
            {"lat": "13.34", "lon": "74.75", "addresstype": "city"},
        ])
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"place": "Udupi"})

        self.assertEqual(response.data["origin"], {"lat": 13.34, "lon": 74.75})

    @patch("locator.views.requests.post")
    @patch("locator.views.requests.get")
    def test_district_with_no_town_of_that_name_still_works(self, mock_get, mock_post):
        # A minor match (a road, a hamlet) must not replace the district.
        mock_get.return_value = mock_response(200, [
            {"lat": "12.84", "lon": "75.25", "addresstype": "state_district"},
            {"lat": "15.10", "lon": "76.90", "addresstype": "road"},
        ])
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"place": "Dakshina Kannada"})

        self.assertEqual(response.data["origin"], {"lat": 12.84, "lon": 75.25})

    @patch("locator.views.requests.post")
    @patch("locator.views.requests.get")
    def test_town_elsewhere_beats_a_shop_or_road_in_karnataka(self, mock_get, mock_post):
        # The Karnataka preference is for places people live in, not for a
        # shop or highway that happens to carry another town's name.
        mock_get.return_value = mock_response(200, [
            {"lat": "12.97", "lon": "77.59", "addresstype": "shop"},
            {"lat": "13.35", "lon": "74.85", "addresstype": "trunk"},
            {"lat": "21.15", "lon": "79.08", "addresstype": "city"},
        ])
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"place": "Nagpur"})

        self.assertEqual(response.data["origin"], {"lat": 21.15, "lon": 79.08})

    @patch("locator.views.requests.post")
    @patch("locator.views.requests.get")
    def test_local_town_names_are_sent_in_the_form_the_map_knows(self, mock_get, mock_post):
        mock_get.return_value = mock_response(200, [{"lat": "14.17", "lon": "75.03", "addresstype": "town"}])
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        self.client.get(self.url, {"place": " SAGAR "})

        self.assertEqual(mock_get.call_args.kwargs["params"]["q"], "Sagara, Shivamogga")

    @patch("locator.views.requests.post")
    @patch("locator.views.requests.get")
    def test_place_outside_karnataka_still_works(self, mock_get, mock_post):
        mock_get.return_value = mock_response(200, [{"lat": "13.08", "lon": "80.28"}])  # Chennai
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"place": "Chennai"})

        self.assertEqual(response.data["origin"], {"lat": 13.08, "lon": 80.28})

    @patch("locator.views.requests.post")
    def test_successful_search_by_lat_lon_skips_geocoding(self, mock_post):
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["origin"], {"lat": 12.9, "lon": 74.85})

    @patch("locator.views.requests.get")
    def test_place_that_does_not_geocode_returns_not_found(self, mock_get):
        mock_get.return_value = mock_response(200, [])  # Nominatim: no matches
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"place": "Nonexistentplacexyz"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("not found", response.data["detail"].lower())

    @patch("locator.views.requests.get")
    def test_geocoding_service_network_error_degrades_gracefully(self, mock_get):
        mock_get.side_effect = requests.ConnectionError("DNS failure")
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"place": "Puttur"})

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    @patch("locator.views.requests.post")
    def test_overpass_failure_degrades_gracefully_after_successful_geocode(self, mock_post):
        mock_post.side_effect = requests.Timeout("timed out")
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    @patch("locator.views.requests.post")
    def test_overpass_primary_mirror_502_falls_back_to_secondary_mirror(self, mock_post):
        # Real-world bug report: overpass-api.de (the single public Overpass
        # instance this view called) returned HTTP 502 -- a known, fairly
        # common failure mode for that specific free shared instance under
        # load, confirmed from the user's own backend log:
        # "WARNING:locator.views:Overpass returned HTTP 502 for locator
        # lookup -- nearby services unavailable." Reproduced here by having
        # the first requests.post() call return a 502, the second (the
        # fallback mirror) succeed -- the view should try the next mirror
        # instead of giving up on the first one's failure.
        mock_post.side_effect = [mock_response(502), mock_response(200, OVERPASS_HIT)]
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(mock_post.call_count, 2)

    @patch("locator.views.requests.post")
    def test_overpass_both_original_mirrors_down_falls_back_to_third_mirror(self, mock_post):
        # Real-world bug report (16 Nov 2026): both of the original two
        # mirrors were down at the same moment -- overpass-api.de returned
        # HTTP 502, then the kumi.systems fallback itself failed with
        # ReadTimeout, confirmed from the user's own backend log:
        # "Overpass mirror https://overpass-api.de/api/interpreter returned
        # HTTP 502" immediately followed by "Overpass request to
        # https://overpass.kumi.systems/api/interpreter failed ...
        # ReadTimeout" and finally "All Overpass mirrors failed". Two
        # independent free public instances can be degraded together, so a
        # third mirror was added -- this reproduces that exact sequence and
        # checks the view now recovers instead of giving up.
        mock_post.side_effect = [
            mock_response(502),
            requests.Timeout("timed out"),
            mock_response(200, OVERPASS_HIT),
        ]
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(mock_post.call_count, 3)

    @patch("locator.views.requests.post")
    def test_overpass_request_timeout_covers_the_querys_own_15s_budget(self, mock_post):
        # Real-world follow-up to the 502-fallback fix: after falling back
        # to the second mirror, that mirror itself then failed with
        # ReadTimeout. _build_overpass_query() bakes "[out:json][timeout:15]"
        # into the query -- i.e. it tells the Overpass SERVER it has up to
        # 15 seconds to compute -- but the HTTP CLIENT was only waiting 10
        # seconds (REQUEST_TIMEOUT_SECONDS) before giving up, so a mirror
        # that was merely slow (not actually broken) got killed prematurely
        # before the budget the query itself declared was even up. The
        # client-side timeout for the Overpass call must be at least as
        # long as the budget the query asks the server for, plus margin for
        # network/transfer time.
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})

        used_timeout = mock_post.call_args.kwargs["timeout"]
        self.assertGreater(used_timeout, 15)

    @patch("locator.views.requests.post")
    def test_no_nearby_services_found_is_a_normal_empty_result_not_an_error(self, mock_post):
        mock_post.return_value = mock_response(200, {"elements": []})
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"], [])

    def test_overpass_mirror_list_contains_no_regional_only_instances(self):
        # Real-world bug report (16 Nov 2026): overpass.osm.ch was added as
        # a fallback mirror, but it only holds data for Switzerland. It
        # answered HTTP 200 with zero elements for Mysuru, so the view
        # reported "no agricultural services found nearby" (error=None)
        # while the same query returned 12 places on the main instance. A
        # regional mirror is worse than no mirror: it turns an outage into
        # a confident wrong answer. Every entry must be a global instance.
        from .views import OVERPASS_URLS

        regional_only_hosts = ["overpass.osm.ch", "overpass.openstreetmap.ru"]
        for url in OVERPASS_URLS:
            for host in regional_only_hosts:
                self.assertNotIn(host, url)
        self.assertGreaterEqual(len(OVERPASS_URLS), 3)

    @patch("locator.views.requests.post")
    def test_overpass_query_matches_ways_and_relations_not_just_point_nodes(self, mock_post):
        # Real-world bug report (16 Nov 2026): searching "Mysuru" and
        # "Puttur" both came back with zero results despite decent OSM
        # coverage. Root cause: the query only matched node[...], but a
        # marketplace/agri shop/government office is very often mapped as
        # a way (a building footprint), not a single point node. `nwr`
        # (node+way+relation) is the fix -- this checks the query sent to
        # Overpass actually asks for all three, not just nodes.
        mock_post.return_value = mock_response(200, {"elements": []})
        self.client.force_authenticate(self.user)

        self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})

        sent_query = mock_post.call_args.kwargs["data"]["data"]
        self.assertIn('nwr["shop"="agrarian"]', sent_query)
        self.assertNotIn('node["shop"="agrarian"]', sent_query)

    @patch("locator.views.requests.post")
    def test_way_or_relation_result_uses_its_center_point_not_skipped(self, mock_post):
        # Companion to the nwr fix above: a way/relation result from
        # Overpass (with the query's "out center" directive) carries its
        # representative point as "center": {"lat": ..., "lon": ...}, not
        # top-level "lat"/"lon" the way a node does. Before this fix such a
        # result would be silently skipped (treated as malformed/missing
        # coordinates) even though it's a real, valid match.
        mock_post.return_value = mock_response(200, {
            "elements": [
                {
                    "id": 99,
                    "type": "way",
                    "center": {"lat": 12.95, "lon": 74.90},
                    "tags": {"amenity": "marketplace", "name": "Devaraja Market"},
                },
            ]
        })
        self.client.force_authenticate(self.user)

        response = self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["lat"], 12.95)
        self.assertEqual(response.data["results"][0]["lon"], 74.90)

    @patch("locator.views.requests.post")
    def test_repeated_nearby_lat_lon_is_served_from_cache_not_a_second_overpass_call(self, mock_post):
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        self.client.force_authenticate(self.user)

        first = self.client.get(self.url, {"lat": "12.90", "lon": "74.85"})
        second = self.client.get(self.url, {"lat": "12.9001", "lon": "74.8499"})  # rounds to same cache key

        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(mock_post.call_count, 1)


def save_place(name="Puttur APMC", category="Market / Mandi", lat=12.76, lon=75.20, **extra):
    return ServicePlace.objects.create(name=name, category=category, lat=lat, lon=lon, **extra)


@patch("locator.views.requests.post")
class SavedPlacesSearchTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.client.force_authenticate(make_user())
        self.url = reverse("locator-nearby")

    def search(self, lat=12.76, lon=75.20):
        return self.client.get(self.url, {"lat": lat, "lon": lon})

    def test_saved_places_answer_without_calling_the_map_servers(self, mock_post):
        mock_post.side_effect = requests.ConnectionError()
        save_place("Far Shop", "Farm Shop", lat=12.80)
        save_place("Near Market", address="Main Road")

        response = self.search()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([r["name"] for r in response.data["results"]], ["Near Market", "Far Shop"])
        self.assertEqual(response.data["results"][1]["distance_km"], 4.4)
        self.assertEqual(response.data["results"][0]["address"], "Main Road")
        mock_post.assert_not_called()

    def test_place_just_outside_the_radius_is_not_listed(self, mock_post):
        mock_post.return_value = mock_response(200, {"elements": []})
        save_place(lat=12.76 + 0.14)  # 15.6 km north
        self.assertEqual(self.search().data["results"], [])

    def test_nothing_saved_nearby_still_searches_live(self, mock_post):
        mock_post.return_value = mock_response(200, OVERPASS_HIT)
        save_place()

        response = self.search(lat=12.90, lon=74.85)

        self.assertEqual(response.data["results"][0]["name"], "Ravi Agri Supplies")

    def test_many_markets_do_not_hide_the_other_services(self, mock_post):
        for i in range(25):
            save_place(f"Market {i}")
        save_place("Vet", "Veterinary Hospital", lat=12.85)

        results = self.search().data["results"]

        self.assertEqual(len(results), 20)
        self.assertEqual(results[-1]["name"], "Vet")


class CleanPlacesTests(APITestCase):
    def test_farm_services_are_kept_with_the_right_category(self):
        for tags, category in [
            ({"shop": "agrarian"}, "Agricultural Supply Shop"),
            ({"shop": "kiosk", "name": "Fertilizer Shop"}, "Agricultural Supply Shop"),
            ({"shop": "greengrocer", "name": "Hopcoms"}, "HOPCOMS Outlet"),
            ({"landuse": "industrial", "name": "APMC Yard"}, "Market / Mandi"),
            ({"building": "office", "name": "Raitha Samparka Kendra"}, "Raitha Samparka Kendra"),
            ({"amenity": "veterinary", "name": "Govt. Veterinary Hospital"}, "Veterinary Hospital"),
        ]:
            with self.subTest(tags=tags):
                self.assertEqual(categorize(tags), category)

    def test_things_that_only_share_the_name_are_left_out(self):
        for tags in [
            {"highway": "residential", "name": "APMC Road"},
            {"amenity": "police", "name": "APMC Police Station"},
            {"amenity": "fast_food", "name": "Hopcoms Juice Stand"},
            {"amenity": "veterinary", "name": "Indira pet clinic"},
            {"office": "insurance", "name": "Agriculture Insurance Company of India Ltd"},
        ]:
            with self.subTest(tags=tags):
                self.assertIsNone(categorize(tags))

    def test_a_market_mapped_twice_is_listed_once(self):
        places = clean_places([
            {"type": "node", "id": 1, "lat": 13.0, "lon": 76.1, "tags": {"amenity": "marketplace", "name": "APMC"}},
            {"type": "way", "id": 2, "center": {"lat": 13.001, "lon": 76.1},
             "tags": {"landuse": "industrial", "name": "APMC Yard"}},
            {"type": "node", "id": 3, "lat": 13.2, "lon": 76.1, "tags": {"amenity": "marketplace", "name": "APMC"}},
        ])
        self.assertEqual([p["id"] for p in places], ["osm:node/1", "osm:node/3"])


class LoadServicePlacesTests(APITestCase):
    def load(self, **options):
        call_command("load_service_places", stdout=StringIO(), stderr=StringIO(), **options)

    def test_loading_twice_adds_nothing_and_keeps_hand_added_places(self):
        save_place("Added by the team")
        self.load()
        count = ServicePlace.objects.count()
        ServicePlace.objects.create(
            external_id="osm:node/0", name="Closed", category="Farm Shop", lat=13, lon=76, source="osm",
        )
        self.load()
        self.assertEqual(ServicePlace.objects.count(), count)
        self.assertTrue(ServicePlace.objects.filter(name="Added by the team").exists())

    def test_saved_files_are_all_inside_karnataka(self):
        self.load()
        self.assertGreater(ServicePlace.objects.count(), 400)
        self.assertFalse(ServicePlace.objects.exclude(lat__range=(11.5, 18.5), lon__range=(74.0, 78.6)).exists())

    @patch("locator.management.commands.load_service_places.requests.post")
    def test_a_partial_download_does_not_replace_the_saved_file(self, mock_post):
        mock_post.return_value = mock_response(200, OVERPASS_HIT | {"elements": []})
        with tempfile.TemporaryDirectory() as folder:
            saved = Path(folder) / "osm.json"
            saved.write_text(json.dumps({"places": []}), encoding="utf-8")
            with patch.object(load_service_places, "OSM_FILE", saved), self.assertRaises(CommandError):
                self.load(download=True)
            self.assertEqual(json.loads(saved.read_text(encoding="utf-8")), {"places": []})
