"""Part C views: treatments, follow-ups, outcome reports and the season summary."""
import datetime
from collections import Counter

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from crops.models import FarmerCropTracker, FarmingDiaryEntry
from scans import ml_model
from scans.models import ScanHistory

from .models import OutcomeReport, TreatmentRecord
from .serializers_outcomes import OutcomeSerializer, TreatmentSerializer
from .throttles import ProtectionRateThrottle

FOLLOW_UP_DAYS = (7, 14)
STOP_ASKING_AFTER_DAYS = 45


def _own_treatments(user):
    return (TreatmentRecord.objects.filter(farmer=user)
            .select_related("disease").prefetch_related("outcomes"))


class TreatmentListCreateView(generics.ListCreateAPIView):
    """GET/POST /api/treatments/ -- the farmer's own treatment records."""
    serializer_class = TreatmentSerializer
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ProtectionRateThrottle]
    pagination_class = None

    def get_queryset(self):
        return _own_treatments(self.request.user)[:100]


def due_day(treatment, today):
    """The follow-up day (7 or 14) now waiting for an answer, or None."""
    answered = {o.day for o in treatment.outcomes.all()}
    elapsed = (today - treatment.applied_on).days
    if elapsed >= 14:
        return None if 14 in answered else 14  # a missed day-7 check is not asked late
    if elapsed >= 7 and 7 not in answered:
        return 7
    return None


class FollowUpListView(APIView):
    """GET /api/treatments/followups/ -- follow-ups waiting for the farmer's answer."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ProtectionRateThrottle]

    def get(self, request):
        today = timezone.localdate()
        since = today - datetime.timedelta(days=STOP_ASKING_AFTER_DAYS)
        out = []
        for t in _own_treatments(request.user).filter(applied_on__gte=since):
            day = due_day(t, today)
            if day:
                out.append({"day": day, "treatment": TreatmentSerializer(t, context={"request": request}).data})
        return Response(out)


class OutcomeCreateView(APIView):
    """
    POST /api/treatments/<id>/outcomes/ -- the farmer's answer at day 7 or
    14, with an optional photo the disease model checks. A model failure
    never blocks the answer (same fail-soft rule as scan upload).
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ProtectionRateThrottle]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, pk):
        treatment = get_object_or_404(TreatmentRecord, pk=pk, farmer=request.user)
        serializer = OutcomeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        day = serializer.validated_data["day"]
        if (timezone.localdate() - treatment.applied_on).days < day:
            return Response({"day": [f"The day-{day} check is not due yet."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                outcome = serializer.save(treatment=treatment)
        except IntegrityError:
            return Response({"day": [f"The day-{day} check was already answered."]}, status=status.HTTP_400_BAD_REQUEST)

        if outcome.photo:
            label, confidence = ml_model.predict(outcome.photo.path)
            if label:
                outcome.photo_label, outcome.photo_confidence = label, confidence
                outcome.save(update_fields=["photo_label", "photo_confidence"])
        return Response(OutcomeSerializer(outcome, context={"request": request}).data, status=status.HTTP_201_CREATED)


ACTIVITIES = ("irrigation", "fertilizer", "spraying", "pruning")


class SeasonSummaryView(APIView):
    """GET /api/treatments/season/<tracker_id>/ -- one crop season at a glance."""
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ProtectionRateThrottle]

    def get(self, request, tracker_id):
        tracker = get_object_or_404(FarmerCropTracker.objects.select_related("crop", "current_stage"),
                                    pk=tracker_id, farmer=request.user)
        entries = FarmingDiaryEntry.objects.filter(tracker=tracker)
        activities = {a: entries.filter(**{f"did_{a}": True}).count() for a in ACTIVITIES}

        scans = ScanHistory.objects.filter(user=request.user, predicted_disease__crop=tracker.crop)
        if tracker.planting_date:
            scans = scans.filter(created_at__date__gte=tracker.planting_date)
        by_disease = Counter(scans.values_list("predicted_disease__name", flat=True))

        treatments = []
        for t in TreatmentRecord.objects.filter(tracker=tracker).prefetch_related("outcomes").select_related("disease"):
            latest = max(t.outcomes.all(), key=lambda o: o.day, default=None)
            treatments.append({
                "id": t.id, "product_name": t.product_name, "applied_on": t.applied_on,
                "disease_name": t.disease.name if t.disease else None,
                "result": latest.result if latest else None, "result_day": latest.day if latest else None,
            })
        return Response({
            "tracker_id": tracker.id,
            "crop": tracker.crop.name,
            "planting_date": tracker.planting_date,
            "current_stage": tracker.current_stage.name if tracker.current_stage else None,
            "diary_entries": entries.count(),
            "activities": activities,
            "scans": {"total": scans.count(),
                      "by_disease": [{"disease": d, "count": c} for d, c in by_disease.most_common()]},
            "treatments": treatments,
        })
