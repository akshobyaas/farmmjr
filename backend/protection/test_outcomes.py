"""
Part C -- treatment records, 7/14-day follow-ups, outcome reports, the
diary hook, expert review, labelled-image export and the season summary.

The CNN is always mocked; no test loads TensorFlow.
"""
import csv
import datetime
import io
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from crops.models import Crop, CropStage, Disease, FarmerCropTracker, FarmingDiaryEntry
from scans.models import ScanHistory

from .models import BioProduct, OutcomeReport, TreatmentRecord

User = get_user_model()
MEDIA = tempfile.mkdtemp(prefix="outcome_tests_")
TODAY = timezone.localdate()


def ago(days):
    return TODAY - datetime.timedelta(days=days)


def image(name="leaf.jpg"):
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="green").save(buf, format="JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


def tearDownModule():
    shutil.rmtree(MEDIA, ignore_errors=True)


class Fixture:
    def build(self):
        self.rice = Crop.objects.create(name="Rice")
        self.stage = CropStage.objects.create(crop=self.rice, name="Flowering / Panicle stage", order=3)
        self.blast = Disease.objects.create(crop=self.rice, name="Blast")
        self.product = BioProduct.objects.create(
            name="Bacillus subtilis foliar spray 0.2% (rice blast)", agent="Bacillus subtilis",
            product_type="bacterial_biocontrol", crop=self.rice, method="foliar_spray", dose="0.2%",
            source_title="TNAU", source_url="https://example.org",
        )
        self.product.diseases.add(self.blast)
        self.farmer = User.objects.create_user(username="farmer_ravi", email="r@example.com", password="x")
        self.other = User.objects.create_user(username="farmer_asha", email="a@example.com", password="x")
        self.admin = User.objects.create_user(username="expert", email="e@example.com", password="x",
                                              role=User.Role.ADMIN)
        self.tracker = FarmerCropTracker.objects.create(farmer=self.farmer, crop=self.rice, current_stage=self.stage,
                                                        planting_date=ago(80))

    def treatment(self, applied_days_ago=0, farmer=None, **extra):
        return TreatmentRecord.objects.create(
            farmer=farmer or self.farmer, tracker=self.tracker, disease=self.blast, product=self.product,
            product_name=self.product.name, applied_on=ago(applied_days_ago), **extra,
        )


class TreatmentApiTests(Fixture, APITestCase):
    def setUp(self):
        self.build()
        self.client.force_authenticate(self.farmer)
        self.url = reverse("treatment-list")

    def test_farmer_logs_a_recommended_product(self):
        response = self.client.post(self.url, {"product": self.product.id, "disease": self.blast.id,
                                               "tracker": self.tracker.id}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        t = TreatmentRecord.objects.get()
        self.assertEqual((t.farmer, t.product_name, t.applied_on, t.origin),
                         (self.farmer, self.product.name, TODAY, "recommendation"))

    def test_free_text_product_needs_a_name(self):
        self.assertEqual(self.client.post(self.url, {"disease": self.blast.id}, format="json").status_code,
                         status.HTTP_400_BAD_REQUEST)
        response = self.client.post(self.url, {"product_name": "Neem oil"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_dates_in_the_future_or_long_ago_are_rejected(self):
        for d in (ago(-1), ago(61)):
            response = self.client.post(self.url, {"product": self.product.id, "applied_on": d.isoformat()}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, d)

    def test_cannot_attach_someone_elses_tracker_or_scan(self):
        theirs = FarmerCropTracker.objects.create(farmer=self.other, crop=self.rice)
        scan = ScanHistory.objects.create(user=self.other)
        for field, value in (("tracker", theirs.id), ("scan", scan.id)):
            response = self.client.post(self.url, {"product": self.product.id, field: value}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, field)

    def test_list_shows_only_own_treatments_with_outcomes(self):
        mine = self.treatment(8)
        OutcomeReport.objects.create(treatment=mine, day=7, result="better")
        self.treatment(farmer=self.other)
        data = self.client.get(self.url).data
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["outcomes"][0]["result"], "better")

    def test_requires_login(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.url).status_code, status.HTTP_401_UNAUTHORIZED)


class FollowUpTests(Fixture, APITestCase):
    def setUp(self):
        self.build()
        self.client.force_authenticate(self.farmer)
        self.url = reverse("treatment-followups")

    def due(self):
        return [(f["treatment"]["id"], f["day"]) for f in self.client.get(self.url).data]

    def test_day_7_and_day_14_become_due(self):
        fresh, week, fortnight = self.treatment(3), self.treatment(7), self.treatment(15)
        self.assertEqual(sorted(self.due()), sorted([(week.id, 7), (fortnight.id, 14)]))

    def test_answered_follow_ups_are_no_longer_due(self):
        t = self.treatment(15)
        OutcomeReport.objects.create(treatment=t, day=14, result="same")
        self.assertEqual(self.due(), [])

    def test_missed_day_7_is_skipped_once_day_14_is_due(self):
        t = self.treatment(20)
        self.assertEqual(self.due(), [(t.id, 14)])

    def test_old_treatments_stop_asking(self):
        self.treatment(46)
        self.assertEqual(self.due(), [])

    def test_only_own_follow_ups(self):
        self.treatment(7, farmer=self.other)
        self.assertEqual(self.due(), [])


@override_settings(MEDIA_ROOT=MEDIA)
@patch("protection.views_outcomes.ml_model.predict", return_value=("rice_blast", 0.91))
class OutcomeReportTests(Fixture, APITestCase):
    def setUp(self):
        self.build()
        self.client.force_authenticate(self.farmer)

    def url(self, t):
        return reverse("treatment-outcomes", args=[t.id])

    def test_farmer_answers_a_due_follow_up(self, mock_predict):
        t = self.treatment(7)
        response = self.client.post(self.url(t), {"day": 7, "result": "better", "note": "fewer spots"})
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        o = OutcomeReport.objects.get()
        self.assertEqual((o.day, o.result, o.expert_status), (7, "better", "pending"))
        mock_predict.assert_not_called()  # no photo, no model call

    def test_photo_is_checked_by_the_model(self, mock_predict):
        t = self.treatment(7)
        response = self.client.post(self.url(t), {"day": 7, "result": "same", "photo": image()}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        o = OutcomeReport.objects.get()
        self.assertEqual((o.photo_label, o.photo_confidence), ("rice_blast", 0.91))
        self.assertTrue(o.photo.name.startswith("outcomes/"))

    def test_model_unavailable_still_saves_the_answer(self, mock_predict):
        mock_predict.return_value = (None, None)
        t = self.treatment(7)
        response = self.client.post(self.url(t), {"day": 7, "result": "same", "photo": image()}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(OutcomeReport.objects.get().photo_label, "")

    def test_fake_image_is_rejected(self, mock_predict):
        t = self.treatment(7)
        fake = SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg")
        self.assertEqual(self.client.post(self.url(t), {"day": 7, "result": "same", "photo": fake}).status_code,
                         status.HTTP_400_BAD_REQUEST)

    def test_follow_up_that_is_not_due_yet_is_rejected(self, mock_predict):
        t = self.treatment(10)
        self.assertEqual(self.client.post(self.url(t), {"day": 14, "result": "better"}).status_code,
                         status.HTTP_400_BAD_REQUEST)

    def test_same_day_cannot_be_answered_twice(self, mock_predict):
        t = self.treatment(7)
        self.client.post(self.url(t), {"day": 7, "result": "better"})
        self.assertEqual(self.client.post(self.url(t), {"day": 7, "result": "worse"}).status_code,
                         status.HTTP_400_BAD_REQUEST)

    def test_invalid_day_or_result(self, mock_predict):
        t = self.treatment(15)
        self.assertEqual(self.client.post(self.url(t), {"day": 10, "result": "better"}).status_code, 400)
        self.assertEqual(self.client.post(self.url(t), {"day": 7, "result": "cured"}).status_code, 400)

    def test_someone_elses_treatment_is_not_found(self, mock_predict):
        t = self.treatment(7, farmer=self.other)
        self.assertEqual(self.client.post(self.url(t), {"day": 7, "result": "better"}).status_code,
                         status.HTTP_404_NOT_FOUND)


class DiaryHookTests(Fixture, TestCase):
    def setUp(self):
        self.build()

    def entry(self, **fields):
        defaults = {"tracker": self.tracker, "entry_date": ago(2), "did_spraying": True,
                    "product_name": "bacillus subtilis foliar spray 0.2% (rice blast)"}
        defaults.update(fields)
        return FarmingDiaryEntry.objects.create(**defaults)

    def test_spraying_with_a_product_creates_a_treatment(self):
        e = self.entry()
        t = TreatmentRecord.objects.get()
        self.assertEqual((t.farmer, t.tracker, t.diary_entry, t.applied_on, t.origin),
                         (self.farmer, self.tracker, e, ago(2), "diary"))
        self.assertEqual(t.product, self.product)  # matched by name, ignoring case

    def test_unknown_product_is_kept_as_free_text(self):
        self.entry(product_name="Homemade neem spray")
        t = TreatmentRecord.objects.get()
        self.assertIsNone(t.product)
        self.assertEqual(t.product_name, "Homemade neem spray")

    def test_no_spraying_or_no_product_creates_nothing(self):
        self.entry(did_spraying=False)
        self.entry(entry_date=ago(3), product_name="")
        self.assertFalse(TreatmentRecord.objects.exists())

    def test_editing_the_entry_updates_the_treatment(self):
        e = self.entry()
        e.product_name, e.entry_date = "Neem oil", ago(1)
        e.save()
        t = TreatmentRecord.objects.get()
        self.assertEqual((t.product_name, t.applied_on, t.product), ("Neem oil", ago(1), None))

    def test_unticking_spraying_removes_an_unanswered_treatment_but_keeps_answered_ones(self):
        e = self.entry()
        e.did_spraying = False
        e.save()
        self.assertFalse(TreatmentRecord.objects.exists())
        e.did_spraying = True
        e.save()
        OutcomeReport.objects.create(treatment=TreatmentRecord.objects.get(), day=7, result="better")
        e.did_spraying = False
        e.save()
        self.assertTrue(TreatmentRecord.objects.exists())


@override_settings(MEDIA_ROOT=MEDIA)
class ExpertReviewTests(Fixture, APITestCase):
    def setUp(self):
        self.build()
        self.client.force_authenticate(self.admin)

    def test_farmers_cannot_review(self):
        self.client.force_authenticate(self.farmer)
        for name in ("review-outcomes", "review-scans"):
            self.assertEqual(self.client.get(reverse(name)).status_code, status.HTTP_403_FORBIDDEN)

    def test_pending_outcomes_are_listed_and_can_be_confirmed(self):
        o = OutcomeReport.objects.create(treatment=self.treatment(8), day=7, result="better")
        listed = self.client.get(reverse("review-outcomes")).data
        self.assertEqual(listed[0]["id"], o.id)
        self.assertEqual(listed[0]["farmer"], "farmer_ravi")
        response = self.client.patch(reverse("review-outcome-detail", args=[o.id]), {"expert_status": "confirmed"},
                                     format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        o.refresh_from_db()
        self.assertEqual((o.expert_status, o.reviewed_by), ("confirmed", self.admin))
        self.assertEqual(self.client.get(reverse("review-outcomes")).data, [])

    def test_invalid_review_status(self):
        o = OutcomeReport.objects.create(treatment=self.treatment(8), day=7, result="better")
        self.assertEqual(self.client.patch(reverse("review-outcome-detail", args=[o.id]), {"expert_status": "maybe"},
                                           format="json").status_code, status.HTTP_400_BAD_REQUEST)

    def test_unreviewed_scans_can_be_labelled(self):
        scan = ScanHistory.objects.create(user=self.farmer, image=image(), predicted_disease=self.blast, confidence=0.7)
        ScanHistory.objects.create(user=self.farmer)  # no image: nothing to review
        listed = self.client.get(reverse("review-scans")).data
        self.assertEqual([s["id"] for s in listed], [scan.id])
        response = self.client.patch(reverse("review-scan-detail", args=[scan.id]),
                                     {"expert_label": self.blast.id, "expert_label_note": "clear lesions"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        scan.refresh_from_db()
        self.assertEqual(scan.expert_label, self.blast)
        self.assertIsNotNone(scan.expert_reviewed_at)
        self.assertEqual(self.client.get(reverse("review-scans")).data, [])

    def test_disease_choices_for_labelling(self):
        data = self.client.get(reverse("review-diseases")).data
        self.assertEqual(data, [{"id": self.blast.id, "name": "Blast", "crop": "Rice"}])
        self.client.force_authenticate(self.farmer)
        self.assertEqual(self.client.get(reverse("review-diseases")).status_code, status.HTTP_403_FORBIDDEN)

    def test_scan_can_be_marked_as_not_any_known_disease(self):
        scan = ScanHistory.objects.create(user=self.farmer, image=image())
        self.client.patch(reverse("review-scan-detail", args=[scan.id]), {"expert_label": None}, format="json")
        scan.refresh_from_db()
        self.assertIsNone(scan.expert_label)
        self.assertIsNotNone(scan.expert_reviewed_at)


@override_settings(MEDIA_ROOT=MEDIA)
class ExportLabelledImagesTests(Fixture, TestCase):
    def setUp(self):
        self.build()
        self.out = Path(tempfile.mkdtemp(prefix="export_"))
        self.addCleanup(shutil.rmtree, self.out, ignore_errors=True)

    def test_copies_expert_labelled_images_by_crop_and_disease_with_a_manifest(self):
        labelled = ScanHistory.objects.create(user=self.farmer, image=image(), expert_label=self.blast,
                                              expert_reviewed_at=timezone.now())
        ScanHistory.objects.create(user=self.farmer, image=image())  # not labelled: skipped
        call_command("export_labelled_images", "--out", str(self.out), stdout=io.StringIO())
        files = list((self.out / "Rice" / "Blast").iterdir())
        self.assertEqual([f.name for f in files], [f"scan_{labelled.id}.jpg"])
        with open(self.out / "manifest.csv", newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(rows[0]["crop"], "Rice")
        self.assertEqual(rows[0]["disease"], "Blast")
        self.assertNotIn("user", rows[0])  # no farmer identity in training data


class SeasonSummaryTests(Fixture, APITestCase):
    def setUp(self):
        self.build()
        self.client.force_authenticate(self.farmer)

    def test_counts_activities_scans_and_treatment_outcomes(self):
        FarmingDiaryEntry.objects.create(tracker=self.tracker, entry_date=ago(5), did_irrigation=True)
        FarmingDiaryEntry.objects.create(tracker=self.tracker, entry_date=ago(4), did_irrigation=True, did_spraying=True,
                                         product_name="Neem oil")
        ScanHistory.objects.create(user=self.farmer, predicted_disease=self.blast)
        t = self.treatment(15)
        OutcomeReport.objects.create(treatment=t, day=14, result="better")
        data = self.client.get(reverse("season-summary", args=[self.tracker.id])).data
        self.assertEqual(data["crop"], "Rice")
        self.assertEqual(data["activities"]["irrigation"], 2)
        self.assertEqual(data["activities"]["spraying"], 1)
        self.assertEqual(data["scans"]["total"], 1)
        self.assertEqual(data["scans"]["by_disease"], [{"disease": "Blast", "count": 1}])
        results = {(x["product_name"], x["result"]) for x in data["treatments"]}
        self.assertIn((self.product.name, "better"), results)
        self.assertIn(("Neem oil", None), results)

    def test_other_farmers_tracker_is_not_found(self):
        theirs = FarmerCropTracker.objects.create(farmer=self.other, crop=self.rice)
        self.assertEqual(self.client.get(reverse("season-summary", args=[theirs.id])).status_code, 404)
