"""
Phase 20 — formal automated test suite for the scans app.

Covers Phase 8's secure upload validation and Phase 12's ownership-based
authorization for scan history. `ml_model.predict`/`disease_lookup` are
mocked throughout -- this suite is about the upload/authorization boundary,
not re-testing the CNN itself (that's Phase 9/10's own concern, and loading
the real TensorFlow model is too slow for a unit-test suite anyway).
"""
import io
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from crops.models import Crop, Disease

from .models import ScanHistory

User = get_user_model()
TEST_MEDIA_ROOT = tempfile.mkdtemp()


def make_user(username="farmer_ravi", email="ravi@example.com"):
    user = User.objects.create_user(username=username, email=email, password="FarmerPass#123")
    user.is_verified = True
    user.save(update_fields=["is_verified"])
    return user


def make_test_image(fmt="JPEG"):
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="green").save(buf, format=fmt)
    buf.seek(0)
    content_type = "image/jpeg" if fmt == "JPEG" else "image/png"
    return SimpleUploadedFile(f"upload.{fmt.lower()}", buf.read(), content_type=content_type)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
@patch("scans.views.ml_model.disease_lookup", return_value=None)
@patch("scans.views.ml_model.predict", return_value=(None, None))
class ScanUploadTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.url = reverse("scan-upload")

    def test_valid_jpeg_upload_succeeds(self, mock_predict, mock_lookup):
        self.client.force_authenticate(self.user)
        response = self.client.post(self.url, {"image": make_test_image("JPEG")}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ScanHistory.objects.count(), 1)
        self.assertEqual(ScanHistory.objects.first().user, self.user)

    def test_upload_is_renamed_server_side_never_trusts_client_filename(self, mock_predict, mock_lookup):
        self.client.force_authenticate(self.user)
        img_buf = io.BytesIO()
        Image.new("RGB", (10, 10)).save(img_buf, format="JPEG")
        malicious = SimpleUploadedFile("../../../../etc/passwd.jpg", img_buf.getvalue(), content_type="image/jpeg")
        response = self.client.post(self.url, {"image": malicious}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        stored_name = ScanHistory.objects.first().image.name
        self.assertNotIn("etc/passwd", stored_name)
        self.assertNotIn("..", stored_name)

    def test_non_image_file_disguised_with_jpg_extension_is_rejected(self, mock_predict, mock_lookup):
        self.client.force_authenticate(self.user)
        fake = SimpleUploadedFile("not_really_an_image.jpg", b"this is just text, not image bytes", content_type="image/jpeg")
        response = self.client.post(self.url, {"image": fake}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(ScanHistory.objects.count(), 0)

    def test_oversized_image_is_rejected(self, mock_predict, mock_lookup):
        self.client.force_authenticate(self.user)
        # JPEG compression makes it hard to reliably force a file over 5MB
        # by pixel content alone, so start from a small valid JPEG and pad
        # it past the limit with COM (comment) segments -- still a
        # perfectly valid, parseable JPEG, just a large one.
        img_buf = io.BytesIO()
        Image.new("RGB", (32, 32), color="green").save(img_buf, format="JPEG")
        jpeg_bytes = img_buf.getvalue()
        padding = b""
        while len(jpeg_bytes) + len(padding) < 6 * 1024 * 1024:
            chunk_len = 65533  # max COM segment payload+length-field size
            padding += b"\xff\xfe" + chunk_len.to_bytes(2, "big") + (b"\x00" * (chunk_len - 2))
        # Insert the padding right after the SOI marker (first 2 bytes).
        padded = jpeg_bytes[:2] + padding + jpeg_bytes[2:]
        self.assertGreater(len(padded), 5 * 1024 * 1024, "padded JPEG wasn't actually over 5MB")
        oversized = SimpleUploadedFile("big.jpg", padded, content_type="image/jpeg")
        response = self.client.post(self.url, {"image": oversized}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_unauthenticated_upload_is_rejected(self, mock_predict, mock_lookup):
        response = self.client.post(self.url, {"image": make_test_image("JPEG")}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class ScanHistoryAuthorizationTests(APITestCase):
    """Phase 12's ownership boundary, kept as a permanent regression test."""

    def setUp(self):
        self.user = make_user()
        self.other = make_user(username="farmer_asha", email="asha@example.com")
        self.own_scan = ScanHistory.objects.create(user=self.user)
        self.other_scan = ScanHistory.objects.create(user=self.other)

    def test_history_list_only_shows_own_scans(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(reverse("scan-history-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = [item["id"] for item in response.data["results"]]
        self.assertIn(self.own_scan.id, ids)
        self.assertNotIn(self.other_scan.id, ids)

    def test_cannot_view_another_users_scan_detail(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(reverse("scan-history-detail", args=[self.other_scan.id]))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_can_view_own_scan_detail(self):
        self.client.force_authenticate(self.user)
        response = self.client.get(reverse("scan-history-detail", args=[self.own_scan.id]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_unauthenticated_history_access_is_rejected(self):
        response = self.client.get(reverse("scan-history-list"))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class ScanHistoryCropFilterTests(APITestCase):
    """
    Phase 12 (Task 12 follow-up) -- Crop Detail's "Recent scans for this
    crop" links out to `/scan/history?crop=<id>`, backed by this
    `?crop=` query param on the list endpoint. Unlike the diary's
    `?tracker=` (required, 400 on missing/invalid), this is a refinement
    param: missing or non-int just falls back to the unfiltered list,
    never a 400.
    """

    def setUp(self):
        self.farmer = make_user()
        self.rice = Crop.objects.create(name="Rice")
        self.pepper = Crop.objects.create(name="Black Pepper")
        self.rice_disease = Disease.objects.create(crop=self.rice, name="Rice Blast")
        self.pepper_disease = Disease.objects.create(crop=self.pepper, name="Pepper Wilt")

    def test_scan_history_list_filters_by_crop_query_param(self):
        matching = ScanHistory.objects.create(user=self.farmer, predicted_disease=self.rice_disease, image=make_test_image())
        other = ScanHistory.objects.create(user=self.farmer, predicted_disease=self.pepper_disease, image=make_test_image())
        self.client.force_authenticate(self.farmer)
        response = self.client.get(f"/api/scans/history/?crop={self.rice_disease.crop_id}")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = [r["id"] for r in response.data["results"]]
        self.assertIn(matching.id, ids)
        self.assertNotIn(other.id, ids)

    def test_invalid_crop_query_param_is_ignored_not_a_400(self):
        scan = ScanHistory.objects.create(user=self.farmer, predicted_disease=self.rice_disease, image=make_test_image())
        self.client.force_authenticate(self.farmer)
        response = self.client.get("/api/scans/history/?crop=not-a-number")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = [r["id"] for r in response.data["results"]]
        self.assertIn(scan.id, ids)

    def test_missing_crop_query_param_returns_unfiltered_list(self):
        rice_scan = ScanHistory.objects.create(user=self.farmer, predicted_disease=self.rice_disease, image=make_test_image())
        pepper_scan = ScanHistory.objects.create(user=self.farmer, predicted_disease=self.pepper_disease, image=make_test_image())
        self.client.force_authenticate(self.farmer)
        response = self.client.get("/api/scans/history/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = [r["id"] for r in response.data["results"]]
        self.assertIn(rice_scan.id, ids)
        self.assertIn(pepper_scan.id, ids)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
@patch("scans.views.ml_model.disease_lookup", return_value=None)
@patch("scans.views.ml_model.predict", return_value=(None, None))
class ScanLocationOptInTests(APITestCase):
    """A scan's location is saved only when the farmer opted in, and only
    rounded to ~1 km -- never their exact position."""

    def setUp(self):
        self.user = make_user()
        self.url = reverse("scan-upload")
        self.client.force_authenticate(self.user)

    def post(self, **extra):
        data = {"image": make_test_image("JPEG"), **extra}
        return self.client.post(self.url, data, format="multipart")

    def test_location_is_ignored_when_farmer_has_not_opted_in(self, *_):
        response = self.post(latitude="12.30414", longitude="76.65295")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        scan = ScanHistory.objects.get()
        self.assertIsNone(scan.latitude)
        self.assertIsNone(scan.longitude)

    def test_location_is_saved_rounded_to_two_decimals_when_opted_in(self, *_):
        self.user.share_scan_location = True
        self.user.save(update_fields=["share_scan_location"])
        response = self.post(latitude="12.30414", longitude="76.65295")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        scan = ScanHistory.objects.get()
        self.assertEqual((scan.latitude, scan.longitude), (12.3, 76.65))

    def test_out_of_range_coordinates_are_rejected(self, *_):
        self.user.share_scan_location = True
        self.user.save(update_fields=["share_scan_location"])
        response = self.post(latitude="123", longitude="76.6")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_only_one_coordinate_is_ignored(self, *_):
        self.user.share_scan_location = True
        self.user.save(update_fields=["share_scan_location"])
        self.post(latitude="12.3")
        self.assertIsNone(ScanHistory.objects.get().latitude)

    def test_coordinates_are_never_echoed_in_the_scan_result(self, *_):
        self.user.share_scan_location = True
        self.user.save(update_fields=["share_scan_location"])
        response = self.post(latitude="12.30414", longitude="76.65295")
        self.assertNotIn("latitude", response.data["scan"])
