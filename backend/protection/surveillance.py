"""
Part A -- farmers' own scans as a local disease-surveillance signal.

Only scans whose owner opted in to location sharing carry coordinates
(already rounded to ~1 km). A scan counts if an expert confirmed its
disease, or if nobody reviewed it yet and the model was at least 60%
confident. Results are aggregated -- who scanned is never returned.
"""
import datetime

from django.db.models import Q
from django.utils import timezone

from scans.models import ScanHistory

from .geo import haversine_km

WINDOW_DAYS = 14
NEARBY_RADIUS_KM = 10
CLUSTER_RADIUS_KM = 25
MIN_CONFIDENCE = 0.6


def credible_shared_scans():
    since = timezone.now() - datetime.timedelta(days=WINDOW_DAYS)
    return (
        ScanHistory.objects.filter(created_at__gte=since, latitude__isnull=False, longitude__isnull=False)
        .filter(
            Q(expert_label__isnull=False)
            | Q(expert_reviewed_at__isnull=True, predicted_disease__isnull=False, confidence__gte=MIN_CONFIDENCE)
        )
        .select_related("expert_label__crop", "predicted_disease__crop")
    )


def _disease(scan):
    return scan.expert_label or scan.predicted_disease


def nearby_disease_counts(lat, lon, scans=None):
    """Per disease: how many credible shared scans fell within 10 km."""
    groups = {}
    for scan in scans if scans is not None else credible_shared_scans():
        km = haversine_km(lat, lon, scan.latitude, scan.longitude)
        if km > NEARBY_RADIUS_KM:
            continue
        disease = _disease(scan)
        g = groups.setdefault(disease.id, {
            "disease_id": disease.id, "disease_name": disease.name, "crop_name": disease.crop.name,
            "count": 0, "nearest_km": km,
        })
        g["count"] += 1
        g["nearest_km"] = min(g["nearest_km"], km)
    out = sorted(groups.values(), key=lambda g: (-g["count"], g["nearest_km"]))
    for g in out:
        g["nearest_km"] = round(g["nearest_km"], 1)
    return out


def scan_clusters(scans, center=None, radius_km=CLUSTER_RADIUS_KM):
    """Scans grouped into ~11 km grid cells (1 decimal place) per disease."""
    cells = {}
    for scan in scans:
        if center and haversine_km(center[0], center[1], scan.latitude, scan.longitude) > radius_km:
            continue
        disease = _disease(scan)
        key = (round(scan.latitude, 1), round(scan.longitude, 1), disease.id)
        cell = cells.setdefault(key, {"lat": key[0], "lon": key[1], "disease_name": disease.name, "count": 0})
        cell["count"] += 1
    return sorted(cells.values(), key=lambda c: -c["count"])
