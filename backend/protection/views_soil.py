"""Part A -- GET/PUT/DELETE /api/soil/ for the farmer's own soil profile."""
import datetime

from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.api_responses import service_unavailable

from .models import SoilProfile
from .soil import fetch_soilgrids
from .throttles import ProtectionRateThrottle

REFRESH_AFTER = datetime.timedelta(days=30)


class SoilProfileSerializer(serializers.ModelSerializer):
    ph = serializers.FloatField(required=False, allow_null=True, min_value=3, max_value=10)
    clay_percent = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=100)
    sand_percent = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=100)
    organic_carbon_g_per_kg = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=200)

    class Meta:
        model = SoilProfile
        fields = ["ph", "clay_percent", "sand_percent", "organic_carbon_g_per_kg", "source", "updated_at"]
        read_only_fields = ["source", "updated_at"]


class SoilView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ProtectionRateThrottle]

    def get(self, request):
        user = request.user
        profile = SoilProfile.objects.filter(user=user).first()
        if profile and profile.source == SoilProfile.Source.SOIL_HEALTH_CARD:
            return Response(SoilProfileSerializer(profile).data)
        if user.home_latitude is None:
            return Response({"detail": "Set your location on your profile to see soil information."})
        fresh = (
            profile is not None
            and profile.latitude == user.home_latitude
            and profile.longitude == user.home_longitude
            and timezone.now() - profile.updated_at < REFRESH_AFTER
        )
        if fresh:
            return Response(SoilProfileSerializer(profile).data)
        values = fetch_soilgrids(user.home_latitude, user.home_longitude)
        if values is None:
            if profile:
                return Response(SoilProfileSerializer(profile).data)
            return service_unavailable("Soil information is unavailable right now. Please try again later.")
        profile, _ = SoilProfile.objects.update_or_create(
            user=user,
            defaults={**values, "source": SoilProfile.Source.SOILGRIDS,
                      "latitude": user.home_latitude, "longitude": user.home_longitude},
        )
        return Response(SoilProfileSerializer(profile).data)

    def put(self, request):
        serializer = SoilProfileSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        profile, _ = SoilProfile.objects.update_or_create(
            user=request.user,
            defaults={**serializer.validated_data, "source": SoilProfile.Source.SOIL_HEALTH_CARD},
        )
        return Response(SoilProfileSerializer(profile).data)

    def delete(self, request):
        SoilProfile.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
