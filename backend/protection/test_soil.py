"""Part A -- soil context from ISRIC SoilGrids, with Soil Health Card override."""
import datetime
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .models import SoilProfile
from .soil import fetch_soilgrids

User = get_user_model()


def layer(name, mean, d_factor=10):
    return {"name": name, "unit_measure": {"d_factor": d_factor},
            "depths": [{"label": "0-5cm", "values": {"mean": mean}}]}


SOILGRIDS_OK = {"properties": {"layers": [
    layer("phh2o", 58), layer("clay", 312), layer("sand", 455), layer("soc", 214),
]}}


def ok(payload=SOILGRIDS_OK):
    return Mock(status_code=200, json=lambda: payload)


class FetchSoilGridsTests(TestCase):
    @patch("protection.soil.requests.get")
    def test_converts_mapped_units_to_ph_percent_and_g_per_kg(self, mock_get):
        mock_get.return_value = ok()
        self.assertEqual(fetch_soilgrids(12.3, 76.6), {
            "ph": 5.8, "clay_percent": 31.2, "sand_percent": 45.5, "organic_carbon_g_per_kg": 21.4,
        })

    @patch("protection.soil.requests.get")
    def test_missing_values_become_none(self, mock_get):
        mock_get.return_value = ok({"properties": {"layers": [layer("phh2o", None)]}})
        self.assertEqual(fetch_soilgrids(12.3, 76.6)["ph"], None)

    @patch("protection.soil.requests.get")
    def test_failures_return_none(self, mock_get):
        mock_get.side_effect = requests.RequestException()
        self.assertIsNone(fetch_soilgrids(12.3, 76.6))
        mock_get.side_effect = None
        mock_get.return_value = Mock(status_code=503, json=lambda: {})
        self.assertIsNone(fetch_soilgrids(12.3, 76.6))
        mock_get.return_value = ok({"unexpected": True})
        self.assertIsNone(fetch_soilgrids(12.3, 76.6))


@patch("protection.views_soil.fetch_soilgrids")
class SoilViewTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="farmer_ravi", email="r@example.com", password="x")
        self.user.home_location = "Mysuru"
        self.user.home_latitude, self.user.home_longitude = 12.30, 76.64
        self.user.home_coords_location = "Mysuru"
        self.user.save()
        self.client.force_authenticate(self.user)
        self.url = reverse("soil")

    def test_first_request_fetches_and_saves_a_soilgrids_estimate(self, mock_fetch):
        mock_fetch.return_value = {"ph": 5.8, "clay_percent": 31.2, "sand_percent": 45.5, "organic_carbon_g_per_kg": 21.4}
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["ph"], 5.8)
        self.assertEqual(response.data["source"], "soilgrids")
        self.assertEqual(SoilProfile.objects.get().user, self.user)

    def test_fresh_estimate_is_not_fetched_again(self, mock_fetch):
        SoilProfile.objects.create(user=self.user, ph=6.0, latitude=12.30, longitude=76.64)
        self.client.get(self.url)
        mock_fetch.assert_not_called()

    def test_estimate_older_than_30_days_is_refreshed(self, mock_fetch):
        mock_fetch.return_value = {"ph": 6.4, "clay_percent": None, "sand_percent": None, "organic_carbon_g_per_kg": None}
        SoilProfile.objects.create(user=self.user, ph=6.0, latitude=12.30, longitude=76.64)
        SoilProfile.objects.update(updated_at=timezone.now() - datetime.timedelta(days=31))
        self.assertEqual(self.client.get(self.url).data["ph"], 6.4)

    def test_soil_health_card_values_are_never_overwritten(self, mock_fetch):
        SoilProfile.objects.create(user=self.user, ph=7.1, source="soil_health_card", latitude=1, longitude=1)
        SoilProfile.objects.update(updated_at=timezone.now() - datetime.timedelta(days=400))
        self.assertEqual(self.client.get(self.url).data["ph"], 7.1)
        mock_fetch.assert_not_called()

    def test_farmer_can_enter_soil_health_card_values(self, mock_fetch):
        response = self.client.put(self.url, {"ph": 6.9, "organic_carbon_g_per_kg": 5.5}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["source"], "soil_health_card")
        self.assertEqual(SoilProfile.objects.get().ph, 6.9)

    def test_impossible_values_are_rejected(self, mock_fetch):
        self.assertEqual(self.client.put(self.url, {"ph": 15}, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.put(self.url, {"clay_percent": 120}, format="json").status_code, status.HTTP_400_BAD_REQUEST)

    def test_delete_goes_back_to_the_estimate(self, mock_fetch):
        SoilProfile.objects.create(user=self.user, ph=7.1, source="soil_health_card")
        self.assertEqual(self.client.delete(self.url).status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(SoilProfile.objects.exists())

    def test_without_coordinates_asks_for_a_location(self, mock_fetch):
        self.user.home_latitude = None
        self.user.save()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("location", response.data["detail"].lower())

    def test_service_failure_without_saved_data_is_a_503(self, mock_fetch):
        mock_fetch.return_value = None
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_service_failure_with_saved_data_returns_the_saved_data(self, mock_fetch):
        mock_fetch.return_value = None
        SoilProfile.objects.create(user=self.user, ph=6.0, latitude=12.30, longitude=76.64)
        SoilProfile.objects.update(updated_at=timezone.now() - datetime.timedelta(days=31))
        self.assertEqual(self.client.get(self.url).data["ph"], 6.0)
