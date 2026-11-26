"""Part B view: biological product recommendations for one disease."""
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from crops.models import Disease, FarmerCropTracker, Recommendation

from .models import BioProduct
from .outlook import get_daily_forecast
from .recommender import recommend
from .throttles import ProtectionRateThrottle


def _int_param(request, name):
    value = request.query_params.get(name)
    if value in (None, ""):
        return None
    try:
        return int(value)
    except ValueError:
        raise ValueError(name)


def _standard_treatment(disease):
    rec = Recommendation.objects.filter(disease=disease).first()
    return rec.treatment_info if rec else None


class ProductRecommendView(APIView):
    """
    GET /api/products/recommend/?disease=<id>[&tracker=<id>] -- up to three
    cited biological options, ranked with their reasons. With a tracker the
    crop's current stage is used. When no option exists, the disease's
    standard treatment advice is returned as `fallback_treatment`.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ProtectionRateThrottle]

    def get(self, request):
        try:
            disease_id = _int_param(request, "disease")
            tracker_id = _int_param(request, "tracker")
        except ValueError as exc:
            return Response({"detail": f"'{exc}' must be a number."}, status=status.HTTP_400_BAD_REQUEST)
        if disease_id is None:
            return Response({"detail": "'disease' is required."}, status=status.HTTP_400_BAD_REQUEST)

        disease = Disease.objects.filter(pk=disease_id).select_related("crop").first()
        if disease is None:
            return Response({"detail": "Disease not found."}, status=status.HTTP_404_NOT_FOUND)

        stage = None
        if tracker_id is not None:
            tracker = (FarmerCropTracker.objects.filter(pk=tracker_id, farmer=request.user)
                       .select_related("current_stage").first())
            if tracker is None:
                return Response({"detail": "Crop tracker not found."}, status=status.HTTP_404_NOT_FOUND)
            if tracker.crop_id != disease.crop_id:
                return Response({"detail": "That disease does not affect this crop."}, status=status.HTTP_400_BAD_REQUEST)
            stage = tracker.current_stage

        forecast_days = None
        location = (request.user.home_location or "").strip()
        has_spray = BioProduct.objects.filter(
            diseases=disease, is_active=True, method=BioProduct.Method.FOLIAR).exists()
        if location and has_spray:
            fc = get_daily_forecast(location)  # a failure only means no spray-day hint
            forecast_days = fc["days"] if fc else None

        products = recommend(disease, stage=stage, forecast_days=forecast_days)
        return Response({
            "disease": {"id": disease.id, "name": disease.name, "crop": disease.crop.name},
            "stage": stage.name if stage else None,
            "products": products,
            "fallback_treatment": None if products else _standard_treatment(disease),
        })
