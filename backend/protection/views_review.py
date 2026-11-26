"""
Part C expert review (admin accounts only): confirm or reject farmers'
outcome reports, and label scan photos with the disease actually shown.
Labelled photos become training data (manage.py export_labelled_images).
"""
from django.utils import timezone
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from crops.models import Disease
from scans.models import ScanHistory

from .models import OutcomeReport
from .permissions import IsAdminExpert
from .serializers_outcomes import ReviewOutcomeSerializer, ReviewScanSerializer
from .throttles import ProtectionRateThrottle

REVIEW_PAGE = 50


class ReviewOutcomeListView(generics.ListAPIView):
    """GET /api/review/outcomes/ -- outcome reports not yet reviewed."""
    serializer_class = ReviewOutcomeSerializer
    permission_classes = [IsAdminExpert]
    throttle_classes = [ProtectionRateThrottle]
    pagination_class = None

    def get_queryset(self):
        return (OutcomeReport.objects.filter(expert_status=OutcomeReport.ExpertStatus.PENDING)
                .select_related("treatment__farmer", "treatment__disease")
                .order_by("created_at")[:REVIEW_PAGE])


class ReviewOutcomeDetailView(generics.UpdateAPIView):
    """PATCH /api/review/outcomes/<id>/ {expert_status}."""
    serializer_class = ReviewOutcomeSerializer
    permission_classes = [IsAdminExpert]
    throttle_classes = [ProtectionRateThrottle]
    queryset = OutcomeReport.objects.select_related("treatment__farmer", "treatment__disease")
    http_method_names = ["patch"]

    def perform_update(self, serializer):
        serializer.save(reviewed_by=self.request.user)


class ReviewScanListView(generics.ListAPIView):
    """GET /api/review/scans/ -- scan photos not yet labelled by an expert."""
    serializer_class = ReviewScanSerializer
    permission_classes = [IsAdminExpert]
    throttle_classes = [ProtectionRateThrottle]
    pagination_class = None

    def get_queryset(self):
        return (ScanHistory.objects.filter(expert_reviewed_at__isnull=True)
                .exclude(image="").exclude(image__isnull=True)
                .select_related("predicted_disease__crop")
                .order_by("-created_at")[:REVIEW_PAGE])


class ReviewScanDetailView(generics.UpdateAPIView):
    """PATCH /api/review/scans/<id>/ {expert_label (disease id or null), expert_label_note}."""
    serializer_class = ReviewScanSerializer
    permission_classes = [IsAdminExpert]
    throttle_classes = [ProtectionRateThrottle]
    queryset = ScanHistory.objects.select_related("predicted_disease__crop")
    http_method_names = ["patch"]

    def perform_update(self, serializer):
        serializer.save(expert_reviewed_at=timezone.now())


class ReviewDiseaseListView(APIView):
    """GET /api/review/diseases/ -- every disease, for the scan-labelling dropdown."""
    permission_classes = [IsAdminExpert]
    throttle_classes = [ProtectionRateThrottle]

    def get(self, request):
        return Response([
            {"id": d.id, "name": d.name, "crop": d.crop.name}
            for d in Disease.objects.select_related("crop").order_by("crop__name", "name")
        ])
