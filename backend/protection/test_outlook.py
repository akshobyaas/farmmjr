"""
Part A -- the 5-day day-by-day risk outlook and the risk map.

The forecast is always mocked (protection.outlook.fetch_daily_forecast);
no test calls OpenWeatherMap.
"""
import datetime
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from crops.models import Crop, CropStage, Disease, DiseaseRiskRule, FarmerCropTracker
from scans.models import ScanHistory

from .outlook import day_meets_rule, tracker_outlook

User = get_user_model()


def day(date, humidity=70, tmin=22.0, tmax=30.0, rain=0.0):
    return {"date": date, "max_humidity_percent": humidity, "min_temp_celsius": tmin,
            "max_temp_celsius": tmax, "rainfall_mm": rain}


FIVE_DAYS = [day(f"2026-11-{25 + i}") for i in range(5)]


def forecast(days=None, coord=None):
    return {"coord": coord or {"lat": 12.3, "lon": 76.64}, "days": days or FIVE_DAYS}


def make_user(username="farmer_ravi", role=User.Role.FARMER, location="Mysuru"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com",
                                     password="FarmerPass#123", role=role)
    user.is_verified = True
    user.home_location = location
    user.save()
    return user


class Fixture:
    def build(self):
        self.crop = Crop.objects.create(name="Arecanut")
        self.stage = CropStage.objects.create(crop=self.crop, name="Fruit development", order=3,
                                              typical_month_start=4, typical_month_end=9)
        self.other_stage = CropStage.objects.create(crop=self.crop, name="Harvest", order=4,
                                                    typical_month_start=9, typical_month_end=12)
        self.koleroga = Disease.objects.create(crop=self.crop, name="Mahali / Koleroga (Bud Rot)")
        self.rule = DiseaseRiskRule.objects.create(
            disease=self.koleroga, humidity_min_percent=85, consecutive_days_required=3,
            risk_level="high", advisory_text="Spray before the rains.", source_citation="ICAR-CPCRI ext17",
        )
        self.empty_rule = DiseaseRiskRule.objects.create(
            disease=Disease.objects.create(crop=self.crop, name="Yellow Leaf Disease (YLD)"),
            consecutive_days_required=1, risk_level="moderate",
            advisory_text="Watch older fronds.", source_citation="ICAR-CPCRI",
        )


class DayRuleTests(Fixture, TestCase):
    def setUp(self):
        self.build()

    def test_humidity_threshold_is_inclusive(self):
        self.assertTrue(day_meets_rule(self.rule, day("d", humidity=85)))
        self.assertFalse(day_meets_rule(self.rule, day("d", humidity=84)))

    def test_temperature_band_must_contain_the_whole_day(self):
        rule = DiseaseRiskRule(temp_min_celsius=22, temp_max_celsius=28)
        self.assertTrue(day_meets_rule(rule, day("d", tmin=23, tmax=27)))
        self.assertFalse(day_meets_rule(rule, day("d", tmin=21, tmax=27)))
        self.assertFalse(day_meets_rule(rule, day("d", tmin=23, tmax=29)))

    def test_rule_without_any_threshold_never_matches(self):
        self.assertFalse(day_meets_rule(self.empty_rule, day("d", humidity=100)))


class TrackerOutlookTests(Fixture, TestCase):
    def setUp(self):
        self.build()
        self.user = make_user()
        self.tracker = FarmerCropTracker.objects.create(farmer=self.user, crop=self.crop, current_stage=self.stage)

    def test_alert_day_is_the_day_the_streak_reaches_the_required_length(self):
        days = [day("2026-11-25", 90), day("2026-11-26", 90), day("2026-11-27", 70),
                day("2026-11-28", 88), day("2026-11-29", 91)]
        result = tracker_outlook(self.tracker, days)
        [rule] = result["rules"]
        self.assertEqual(rule["days"], [True, True, False, True, True])
        self.assertIsNone(rule["alert_on"])  # never 3 in a row
        self.assertIsNone(result["highest_risk"])

        days[2] = day("2026-11-27", 86)
        rule = tracker_outlook(self.tracker, days)["rules"][0]
        self.assertEqual(rule["alert_on"], "2026-11-27")
        self.assertEqual(tracker_outlook(self.tracker, days)["highest_risk"], "high")

    def test_rules_without_thresholds_are_left_out(self):
        names = [r["disease_name"] for r in tracker_outlook(self.tracker, FIVE_DAYS)["rules"]]
        self.assertEqual(names, ["Mahali / Koleroga (Bud Rot)"])

    def test_rules_for_other_stages_are_left_out(self):
        self.rule.applicable_stages.add(self.other_stage)
        self.assertEqual(tracker_outlook(self.tracker, FIVE_DAYS)["rules"], [])

    def test_each_rule_reports_its_thresholds_and_disease_id(self):
        rule = tracker_outlook(self.tracker, FIVE_DAYS)["rules"][0]
        self.assertEqual(rule["thresholds"]["humidity_min_percent"], 85)
        self.assertEqual(rule["disease_id"], self.koleroga.id)
        self.assertEqual(rule["source_citation"], "ICAR-CPCRI ext17")


@patch("protection.outlook.fetch_daily_forecast")
class RiskOutlookViewTests(Fixture, APITestCase):
    def setUp(self):
        cache.clear()
        self.build()
        self.user = make_user()
        self.tracker = FarmerCropTracker.objects.create(farmer=self.user, crop=self.crop, current_stage=self.stage)
        self.url = reverse("risk-outlook")
        self.client.force_authenticate(self.user)

    def test_returns_days_and_one_outlook_per_active_tracker(self, mock_fc):
        mock_fc.return_value = forecast()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["days"]), 5)
        self.assertEqual(response.data["trackers"][0]["tracker_id"], self.tracker.id)

    def test_saves_the_forecast_city_coordinates_on_the_user(self, mock_fc):
        mock_fc.return_value = forecast(coord={"lat": 12.2958, "lon": 76.6394})
        self.client.get(self.url)
        self.user.refresh_from_db()
        self.assertEqual((self.user.home_latitude, self.user.home_longitude), (12.2958, 76.6394))
        self.assertEqual(self.user.home_coords_location, "Mysuru")

    def test_forecast_is_cached_per_location(self, mock_fc):
        mock_fc.return_value = forecast()
        self.client.get(self.url)
        self.client.get(self.url)
        self.assertEqual(mock_fc.call_count, 1)

    def test_no_location_is_a_plain_message_not_an_error(self, mock_fc):
        self.user.home_location = ""
        self.user.save()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("location", response.data["detail"].lower())
        mock_fc.assert_not_called()

    def test_forecast_failure_is_a_503(self, mock_fc):
        mock_fc.return_value = None
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_503_SERVICE_UNAVAILABLE)

    def test_requires_login(self, mock_fc):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)


@patch("protection.outlook.fetch_daily_forecast")
class RiskMapViewTests(Fixture, APITestCase):
    def setUp(self):
        cache.clear()
        self.build()
        self.user = make_user()
        self.user.home_latitude, self.user.home_longitude = 12.30, 76.64
        self.user.home_coords_location = "Mysuru"
        self.user.save()
        FarmerCropTracker.objects.create(farmer=self.user, crop=self.crop, current_stage=self.stage)
        self.neighbour = make_user("farmer_asha", location="Mandya")
        self.neighbour.home_latitude, self.neighbour.home_longitude = 12.52, 76.90
        self.neighbour.home_coords_location = "Mandya"
        self.neighbour.save()
        FarmerCropTracker.objects.create(farmer=self.neighbour, crop=self.crop, current_stage=self.stage)
        self.admin = make_user("admin_expert", role=User.Role.ADMIN)
        self.url = reverse("risk-map")

    def scan(self, lat, lon, confidence=0.9, days_ago=1, disease=None, user=None, expert=None):
        s = ScanHistory.objects.create(user=user or self.neighbour, predicted_disease=disease or self.koleroga,
                                       confidence=confidence, latitude=lat, longitude=lon, expert_label=expert)
        ScanHistory.objects.filter(pk=s.pk).update(created_at=timezone.now() - datetime.timedelta(days=days_ago))
        return s

    def test_farmer_sees_only_their_own_farm(self, mock_fc):
        mock_fc.return_value = forecast()
        self.client.force_authenticate(self.user)
        farms = self.client.get(self.url).data["farms"]
        self.assertEqual(len(farms), 1)
        self.assertTrue(farms[0]["is_own"])
        self.assertEqual(farms[0]["trackers"][0]["crop_name"], "Arecanut")

    def test_admin_sees_every_farm_with_coordinates(self, mock_fc):
        mock_fc.return_value = forecast()
        self.client.force_authenticate(self.admin)
        self.assertEqual(len(self.client.get(self.url).data["farms"]), 2)

    def test_farm_risk_level_comes_from_the_outlook(self, mock_fc):
        mock_fc.return_value = forecast(days=[day(f"2026-11-{25 + i}", 90) for i in range(5)])
        self.client.force_authenticate(self.user)
        farm = self.client.get(self.url).data["farms"][0]
        self.assertEqual(farm["trackers"][0]["highest_risk"], "high")

    def test_nearby_scans_count_confident_recent_shared_scans_within_10_km(self, mock_fc):
        mock_fc.return_value = forecast()
        self.scan(12.31, 76.65)                       # ~1.5 km away: counted
        self.scan(12.33, 76.66, confidence=0.4)       # low confidence: not counted
        self.scan(12.32, 76.63, days_ago=20)          # too old: not counted
        self.scan(12.80, 76.64)                       # ~55 km away: not counted
        self.scan(12.31, 76.64, confidence=0.3, expert=self.koleroga)  # expert-confirmed: counted
        self.client.force_authenticate(self.user)
        nearby = self.client.get(self.url).data["nearby_scans"]
        self.assertEqual(len(nearby), 1)
        self.assertEqual(nearby[0]["disease_name"], "Mahali / Koleroga (Bud Rot)")
        self.assertEqual(nearby[0]["count"], 2)

    def test_scan_clusters_never_expose_who_scanned(self, mock_fc):
        mock_fc.return_value = forecast()
        self.scan(12.31, 76.65)
        self.client.force_authenticate(self.user)
        cluster = self.client.get(self.url).data["scan_clusters"][0]
        self.assertEqual(set(cluster), {"lat", "lon", "disease_name", "count"})

    def test_farm_without_coordinates_is_left_off_the_map(self, mock_fc):
        mock_fc.return_value = None
        self.user.home_latitude = None
        self.user.save()
        self.client.force_authenticate(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["farms"], [])
