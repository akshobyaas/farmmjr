"""Part C serializers: treatments, outcome reports and expert review."""
import datetime

from django.utils import timezone
from rest_framework import serializers

from crops.models import Disease, FarmerCropTracker
from scans.models import ScanHistory
from scans.validators import validate_and_sanitize_image

from .models import BioProduct, OutcomeReport, TreatmentRecord

MAX_BACKDATE_DAYS = 60


class OutcomeSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutcomeReport
        fields = ["id", "day", "result", "note", "photo", "photo_label", "photo_confidence", "expert_status", "created_at"]
        read_only_fields = ["id", "photo_label", "photo_confidence", "expert_status", "created_at"]

    def validate_photo(self, value):
        return validate_and_sanitize_image(value, allow_none=True)


class TreatmentSerializer(serializers.ModelSerializer):
    product = serializers.PrimaryKeyRelatedField(queryset=BioProduct.objects.filter(is_active=True),
                                                 required=False, allow_null=True)
    disease = serializers.PrimaryKeyRelatedField(queryset=Disease.objects.all(), required=False, allow_null=True)
    tracker = serializers.PrimaryKeyRelatedField(queryset=FarmerCropTracker.objects.all(), required=False, allow_null=True)
    scan = serializers.PrimaryKeyRelatedField(queryset=ScanHistory.objects.all(), required=False, allow_null=True)
    product_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    applied_on = serializers.DateField(required=False)
    disease_name = serializers.CharField(source="disease.name", read_only=True, default=None)
    outcomes = OutcomeSerializer(many=True, read_only=True)

    class Meta:
        model = TreatmentRecord
        fields = ["id", "product", "product_name", "disease", "disease_name", "tracker", "scan",
                  "applied_on", "origin", "outcomes", "created_at"]
        read_only_fields = ["id", "origin", "created_at"]

    def validate_applied_on(self, value):
        today = timezone.localdate()
        if value > today:
            raise serializers.ValidationError("The date cannot be in the future.")
        if value < today - datetime.timedelta(days=MAX_BACKDATE_DAYS):
            raise serializers.ValidationError(f"Only the last {MAX_BACKDATE_DAYS} days can be logged.")
        return value

    def validate_tracker(self, value):
        if value is not None and value.farmer_id != self.context["request"].user.id:
            raise serializers.ValidationError("Crop tracker not found.")
        return value

    def validate_scan(self, value):
        if value is not None and value.user_id != self.context["request"].user.id:
            raise serializers.ValidationError("Scan not found.")
        return value

    def validate(self, attrs):
        product = attrs.get("product")
        name = (attrs.get("product_name") or "").strip()
        if not product and not name:
            raise serializers.ValidationError({"product_name": "Choose a product or type its name."})
        attrs["product_name"] = product.name if product else name
        return attrs

    def create(self, validated_data):
        validated_data.setdefault("applied_on", timezone.localdate())
        return TreatmentRecord.objects.create(
            farmer=self.context["request"].user, origin=TreatmentRecord.Origin.RECOMMENDATION, **validated_data,
        )


class ReviewOutcomeSerializer(serializers.ModelSerializer):
    farmer = serializers.CharField(source="treatment.farmer.username", read_only=True)
    product_name = serializers.CharField(source="treatment.product_name", read_only=True)
    disease_name = serializers.CharField(source="treatment.disease.name", read_only=True, default=None)
    applied_on = serializers.DateField(source="treatment.applied_on", read_only=True)

    class Meta:
        model = OutcomeReport
        fields = ["id", "farmer", "product_name", "disease_name", "applied_on", "day", "result", "note",
                  "photo", "photo_label", "photo_confidence", "expert_status", "created_at"]
        read_only_fields = [f for f in fields if f != "expert_status"]


class ReviewScanSerializer(serializers.ModelSerializer):
    predicted_disease_name = serializers.CharField(source="predicted_disease.name", read_only=True, default=None)
    crop_name = serializers.CharField(source="predicted_disease.crop.name", read_only=True, default=None)
    expert_label = serializers.PrimaryKeyRelatedField(queryset=Disease.objects.all(), allow_null=True, required=False)

    class Meta:
        model = ScanHistory
        fields = ["id", "image", "predicted_disease", "predicted_disease_name", "crop_name", "confidence",
                  "created_at", "expert_label", "expert_label_note", "expert_reviewed_at"]
        read_only_fields = ["id", "image", "predicted_disease", "confidence", "created_at", "expert_reviewed_at"]
