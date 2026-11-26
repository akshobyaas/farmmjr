"""
Part B -- the cited biological product catalogue and the recommender.

The forecast is always mocked; no test calls OpenWeatherMap.
"""
import datetime
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from crops.models import Crop, CropStage, Disease, FarmerCropTracker, Recommendation

from .catalogue import PRODUCTS, seed_bio_products
from .evidence import MIN_REPORTS, success_stats
from .models import BioProduct, OutcomeReport, TreatmentRecord
from .recommender import recommend

User = get_user_model()

NOV = datetime.date(2026, 11, 25)
MAY = datetime.date(2026, 5, 20)


def day(date, humidity=70, rain=0.0):
    return {"date": date, "max_humidity_percent": humidity, "min_temp_celsius": 22.0,
            "max_temp_celsius": 30.0, "rainfall_mm": rain}


class RiceFixture:
    def build(self):
        self.rice = Crop.objects.create(name="Rice")
        self.germination = CropStage.objects.create(crop=self.rice, name="Germination", order=1)
        self.tillering = CropStage.objects.create(crop=self.rice, name="Vegetative growth / Tillering", order=2)
        self.panicle = CropStage.objects.create(crop=self.rice, name="Flowering / Panicle stage", order=3)
        self.blast = Disease.objects.create(crop=self.rice, name="Blast")
        self.brown_spot = Disease.objects.create(crop=self.rice, name="Brown Spot")
        self.blight = Disease.objects.create(crop=self.rice, name="Bacterial Leaf Blight")
        self.tungro = Disease.objects.create(crop=self.rice, name="Tungro")
        Recommendation.objects.create(disease=self.tungro, treatment_info="Control leafhoppers.")

    def product(self, name, disease=None, stages=(), method="soil_application", months="", **extra):
        p = BioProduct.objects.create(
            name=name, agent="Agent", product_type="bacterial_biocontrol", crop=self.rice, method=method,
            dose="10 g/kg", timing="t", months=months, source_title="TNAU", source_url="https://example.org", **extra,
        )
        p.diseases.add(disease or self.blast)
        p.stages.set(stages)
        return p


class CatalogueSeedTests(RiceFixture, TestCase):
    def setUp(self):
        self.build()

    def test_every_entry_is_cited(self):
        for entry in PRODUCTS:
            title, url = entry["source"]
            self.assertTrue(title and url.startswith("https://"), entry["name"])
            self.assertTrue(entry["dose"], entry["name"])

    def test_seed_creates_rice_products_and_links_diseases_and_stages(self):
        seed_bio_products()
        seed_treatment = BioProduct.objects.get(name="Bacillus subtilis seed treatment (rice)")
        self.assertEqual(set(seed_treatment.diseases.all()), {self.blast, self.brown_spot})
        self.assertEqual(list(seed_treatment.stages.all()), [self.germination])

    def test_entries_for_crops_not_in_the_database_are_skipped(self):
        seed_bio_products()
        self.assertFalse(BioProduct.objects.exclude(crop=self.rice).exists())

    def test_seed_is_idempotent_and_updates_in_place(self):
        seed_bio_products()
        count = BioProduct.objects.count()
        BioProduct.objects.filter(name="Bacillus subtilis seed treatment (rice)").update(dose="old")
        self.assertEqual(seed_bio_products(), (0, count))
        self.assertEqual(BioProduct.objects.count(), count)
        self.assertNotEqual(BioProduct.objects.get(name="Bacillus subtilis seed treatment (rice)").dose, "old")

    def test_management_command(self):
        out = StringIO()
        call_command("seed_bio_products", stdout=out)
        self.assertIn("created", out.getvalue())
        self.assertTrue(BioProduct.objects.exists())


class EvidenceTests(RiceFixture, TestCase):
    def setUp(self):
        self.build()
        self.p = self.product("Bacillus soil")
        self.farmer = User.objects.create_user(username="f", email="f@example.com", password="x")

    def report(self, result, day=14, disease=None, expert="pending", product=None):
        t = TreatmentRecord.objects.create(farmer=self.farmer, disease=disease or self.blast, product=product or self.p,
                                           product_name="x", applied_on=NOV)
        OutcomeReport.objects.create(treatment=t, day=day, result=result, expert_status=expert)
        return t

    def test_rate_is_shrunk_towards_one_half(self):
        for _ in range(5):
            self.report("better")
        stats = success_stats([self.p], self.blast)[self.p.id]
        self.assertEqual(stats["reports"], 5)
        self.assertEqual(stats["better"], 5)
        self.assertAlmostEqual(stats["rate"], 7 / 9)

    def test_day_14_answer_wins_over_day_7(self):
        t = self.report("worse", day=7)
        OutcomeReport.objects.create(treatment=t, day=14, result="better")
        self.assertEqual(success_stats([self.p], self.blast)[self.p.id]["better"], 1)

    def test_not_sure_rejected_and_other_disease_answers_are_ignored(self):
        self.report("not_sure")
        self.report("better", expert="rejected")
        self.report("better", disease=self.brown_spot)
        self.assertEqual(success_stats([self.p], self.blast)[self.p.id]["reports"], 0)

    def test_product_without_reports_has_zero(self):
        self.assertEqual(success_stats([self.p], self.blast)[self.p.id], {"reports": 0, "better": 0, "rate": None})


class RecommenderTests(RiceFixture, TestCase):
    def setUp(self):
        self.build()

    def names(self, results):
        return [r["name"] for r in results]

    def test_only_active_products_for_the_disease(self):
        self.product("For blast")
        self.product("For brown spot", disease=self.brown_spot)
        self.product("Withdrawn", is_active=False)
        self.assertEqual(self.names(recommend(self.blast, today=NOV)), ["For blast"])

    def test_products_for_another_stage_are_excluded(self):
        self.product("Seed", stages=[self.germination])
        self.product("Any stage")
        self.assertEqual(self.names(recommend(self.blast, stage=self.panicle, today=NOV)), ["Any stage"])
        self.assertEqual(len(recommend(self.blast, today=NOV)), 2)  # no stage known: nothing excluded

    def test_stage_match_ranks_first_and_says_why(self):
        self.product("Any stage")
        self.product("Panicle spray", stages=[self.panicle])
        [first, second] = recommend(self.blast, stage=self.panicle, today=NOV)
        self.assertEqual(first["name"], "Panicle spray")
        self.assertTrue(any("Flowering / Panicle stage" in r for r in first["reasons"]))

    def test_season_window_raises_and_lowers_the_score(self):
        self.product("Monsoon", months="5,6")
        self.product("No season")
        self.assertEqual(self.names(recommend(self.blast, today=MAY)), ["Monsoon", "No season"])
        self.assertEqual(self.names(recommend(self.blast, today=NOV)), ["No season", "Monsoon"])
        off = recommend(self.blast, today=NOV)[1]
        self.assertTrue(any("outside" in r.lower() for r in off["reasons"]))

    def test_outcomes_count_only_from_the_minimum_number_of_reports(self):
        good, other = self.product("Good"), self.product("Alpha")
        farmer = User.objects.create_user(username="f", email="f@example.com", password="x")
        for i in range(MIN_REPORTS):
            t = TreatmentRecord.objects.create(farmer=farmer, disease=self.blast, product=good, product_name="g", applied_on=NOV)
            if i < MIN_REPORTS - 1:
                OutcomeReport.objects.create(treatment=t, day=14, result="better")
        results = recommend(self.blast, today=NOV)
        self.assertEqual(self.names(results), ["Alpha", "Good"])  # 4 reports: tie, alphabetical
        self.assertIsNone(results[1]["evidence"]["rate"])
        OutcomeReport.objects.create(treatment=TreatmentRecord.objects.get(product=good, outcomes__isnull=True), day=14, result="better")
        results = recommend(self.blast, today=NOV)
        self.assertEqual(results[0]["name"], "Good")
        self.assertEqual(results[0]["evidence"]["reports"], MIN_REPORTS)

    def test_at_most_three_results_with_source_and_dose(self):
        for i in range(5):
            self.product(f"P{i}")
        results = recommend(self.blast, today=NOV)
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0]["source_url"], "https://example.org")
        self.assertEqual(results[0]["dose"], "10 g/kg")

    def test_best_day_is_the_driest_forecast_day_for_sprays_only(self):
        self.product("Spray", method="foliar_spray")
        self.product("Soil")
        days = [day("2026-11-25", rain=4), day("2026-11-26", rain=0.0), day("2026-11-27", rain=0.0)]
        by_name = {r["name"]: r for r in recommend(self.blast, today=NOV, forecast_days=days)}
        self.assertEqual(by_name["Spray"]["best_day"], "2026-11-26")
        self.assertIsNone(by_name["Soil"]["best_day"])

    def test_disease_without_products_returns_empty(self):
        self.assertEqual(recommend(self.tungro, today=NOV), [])


@patch("protection.outlook.fetch_daily_forecast")
class RecommendViewTests(RiceFixture, APITestCase):
    def setUp(self):
        cache.clear()
        self.build()
        self.user = User.objects.create_user(username="farmer_ravi", email="r@example.com", password="x")
        self.user.home_location = "Mandya"
        self.user.save()
        self.tracker = FarmerCropTracker.objects.create(farmer=self.user, crop=self.rice, current_stage=self.panicle)
        self.client.force_authenticate(self.user)
        self.url = reverse("product-recommend")

    def test_returns_products_for_the_disease(self, mock_fc):
        mock_fc.return_value = None
        self.product("Bacillus soil")
        response = self.client.get(self.url, {"disease": self.blast.id})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["disease"]["name"], "Blast")
        self.assertEqual(response.data["products"][0]["name"], "Bacillus soil")
        self.assertIsNone(response.data["fallback_treatment"])

    def test_tracker_stage_is_used(self, mock_fc):
        mock_fc.return_value = None
        self.product("Seed", stages=[self.germination])
        response = self.client.get(self.url, {"disease": self.blast.id, "tracker": self.tracker.id})
        self.assertEqual(response.data["products"], [])
        self.assertEqual(response.data["stage"], "Flowering / Panicle stage")

    def test_forecast_gives_spray_day_and_its_failure_is_not_an_error(self, mock_fc):
        self.product("Spray", method="foliar_spray")
        mock_fc.return_value = {"coord": None, "days": [day("2026-11-25", rain=3), day("2026-11-26")]}
        self.assertEqual(self.client.get(self.url, {"disease": self.blast.id}).data["products"][0]["best_day"], "2026-11-26")
        cache.clear()
        mock_fc.return_value = None
        response = self.client.get(self.url, {"disease": self.blast.id})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["products"][0]["best_day"])

    def test_no_products_falls_back_to_the_disease_treatment(self, mock_fc):
        response = self.client.get(self.url, {"disease": self.tungro.id})
        self.assertEqual(response.data["products"], [])
        self.assertEqual(response.data["fallback_treatment"], "Control leafhoppers.")
        mock_fc.assert_not_called()

    def test_no_products_and_no_recommendation_gives_null_fallback(self, mock_fc):
        self.assertIsNone(self.client.get(self.url, {"disease": self.blast.id}).data["fallback_treatment"])

    def test_bad_requests(self, mock_fc):
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(self.url, {"disease": "abc"}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(self.url, {"disease": 99999}).status_code, status.HTTP_404_NOT_FOUND)

    def test_tracker_must_be_the_farmers_own_and_the_same_crop(self, mock_fc):
        other = User.objects.create_user(username="asha", email="a@example.com", password="x")
        theirs = FarmerCropTracker.objects.create(farmer=other, crop=self.rice)
        self.assertEqual(self.client.get(self.url, {"disease": self.blast.id, "tracker": theirs.id}).status_code,
                         status.HTTP_404_NOT_FOUND)
        pepper = Crop.objects.create(name="Black Pepper")
        foot_rot = Disease.objects.create(crop=pepper, name="Foot rot")
        self.assertEqual(self.client.get(self.url, {"disease": foot_rot.id, "tracker": self.tracker.id}).status_code,
                         status.HTTP_400_BAD_REQUEST)

    def test_requires_login(self, mock_fc):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url, {"disease": self.blast.id}).status_code, status.HTTP_401_UNAUTHORIZED)
