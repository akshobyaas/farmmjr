"""Part A views: the 5-day risk outlook and the risk map."""
from django.contrib.auth import get_user_model
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.api_responses import service_unavailable
from crops.models import FarmerCropTracker

from .outlook import get_daily_forecast, remember_home_coords, tracker_outlook
from .surveillance import credible_shared_scans, nearby_disease_counts, scan_clusters
from .throttles import ProtectionRateThrottle

User = get_user_model()

MAX_MAP_LOCATIONS = 30  # an admin map triggers at most this many forecast lookups


def _active_trackers(user):
    return list(
        FarmerCropTracker.objects.filter(farmer=user, is_active=True).select_related("crop", "current_stage")
    )


class RiskOutlookView(APIView):
    """
    GET /api/risk/outlook/ -- the farmer's 5-day forecast plus, for every
    active crop tracker, which risk rules each day meets and the day an
    alert actually fires.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ProtectionRateThrottle]

    def get(self, request):
        location = (request.user.home_location or "").strip()
        if not location:
            return Response({"detail": "Set your location on your profile to see the risk outlook."})
        fc = get_daily_forecast(location)
        if fc is None:
            return service_unavailable("The risk outlook is unavailable right now. Please try again later.")
        remember_home_coords(request.user, fc)
        return Response({
            "location": location,
            "coord": fc.get("coord"),
            "days": fc["days"],
            "trackers": [tracker_outlook(t, fc["days"]) for t in _active_trackers(request.user)],
        }, status=status.HTTP_200_OK)


class RiskMapView(APIView):
    """
    GET /api/risk/map/ -- farms with their current highest risk, plus the
    scan-based surveillance signal. A farmer sees their own farm and the
    scan clusters within 25 km; an admin sees every farm and every cluster.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ProtectionRateThrottle]

    def get(self, request):
        user = request.user
        is_admin = user.role == User.Role.ADMIN
        if is_admin:
            owners = list(
                User.objects.filter(crop_trackers__is_active=True).exclude(home_location="").distinct()
            )
        else:
            owners = [user]

        forecasts = {}
        farms = []
        for owner in owners:
            location = (owner.home_location or "").strip()
            if not location:
                continue
            if location not in forecasts and len(forecasts) < MAX_MAP_LOCATIONS:
                forecasts[location] = get_daily_forecast(location)
            fc = forecasts.get(location)
            if fc:
                remember_home_coords(owner, fc)
            if owner.home_latitude is None:
                continue
            trackers = _active_trackers(owner)
            farms.append({
                "is_own": owner.id == user.id,
                "farmer": owner.username if is_admin else None,
                "location": location,
                "lat": owner.home_latitude,
                "lon": owner.home_longitude,
                "trackers": [
                    {
                        "tracker_id": t.id,
                        "crop_name": t.crop.name,
                        "current_stage": t.current_stage.name if t.current_stage else None,
                        "highest_risk": tracker_outlook(t, fc["days"])["highest_risk"] if fc else None,
                    }
                    for t in trackers
                ],
            })

        scans = list(credible_shared_scans())
        own = next((f for f in farms if f["is_own"]), None)
        if is_admin:
            clusters = scan_clusters(scans)
        elif own:
            clusters = scan_clusters(scans, center=(own["lat"], own["lon"]))
        else:
            clusters = []
        nearby = nearby_disease_counts(own["lat"], own["lon"], scans) if own else []

        return Response({"farms": farms, "nearby_scans": nearby, "scan_clusters": clusters})
