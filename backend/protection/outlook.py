"""
Part A -- day-by-day disease-risk outlook.

The original risk engine (crops/risk_engine.py) checks a 3-day AGGREGATE,
so it cannot tell whether humid days actually came in a row. This module
evaluates the same DiseaseRiskRule thresholds against each forecast day
separately and finds the first day a rule's "N days in a row" condition is
really met, which is what the Risk Map's outlook strip shows.
"""
import hashlib

from django.core.cache import cache

from crops.models import DiseaseRiskRule
from weather.forecast import fetch_daily_forecast

FORECAST_CACHE_SECONDS = 600  # 10 minutes, same as the risk-alerts cache

RISK_ORDER = {"high": 0, "moderate": 1, "low": 2}


def _cache_key(location):
    return "daily_forecast:" + hashlib.sha256(location.strip().lower().encode()).hexdigest()


def get_daily_forecast(location):
    """fetch_daily_forecast with a short cache; None on failure (never cached)."""
    key = _cache_key(location)
    cached = cache.get(key)
    if cached is not None:
        return cached
    result = fetch_daily_forecast(location)
    if result is not None:
        cache.set(key, result, FORECAST_CACHE_SECONDS)
    return result


def remember_home_coords(user, forecast):
    """
    Store the forecast city's coordinates on the user, so the farm can be
    placed on the risk map. Only written when the location changed or no
    coordinates are stored yet -- not on every request.
    """
    coord = (forecast or {}).get("coord")
    location = (user.home_location or "").strip()
    if not coord or not location:
        return
    if user.home_coords_location == location and user.home_latitude is not None:
        return
    user.home_latitude = coord["lat"]
    user.home_longitude = coord["lon"]
    user.home_coords_location = location
    user.save(update_fields=["home_latitude", "home_longitude", "home_coords_location"])


def rule_has_thresholds(rule):
    return any(v is not None for v in (
        rule.humidity_min_percent, rule.rainfall_min_mm, rule.temp_min_celsius, rule.temp_max_celsius,
    ))


def day_meets_rule(rule, day):
    """True if one forecast day meets every threshold the rule sets."""
    if not rule_has_thresholds(rule):
        return False
    if rule.humidity_min_percent is not None and day["max_humidity_percent"] < rule.humidity_min_percent:
        return False
    if rule.rainfall_min_mm is not None and day["rainfall_mm"] < rule.rainfall_min_mm:
        return False
    if rule.temp_min_celsius is not None and day["min_temp_celsius"] < rule.temp_min_celsius:
        return False
    if rule.temp_max_celsius is not None and day["max_temp_celsius"] > rule.temp_max_celsius:
        return False
    return True


def _applicable_rules(tracker):
    rules = (
        DiseaseRiskRule.objects.filter(disease__crop=tracker.crop)
        .select_related("disease")
        .prefetch_related("applicable_stages")
        .order_by("id")
    )
    out = []
    for rule in rules:
        if not rule_has_thresholds(rule):
            continue
        stage_ids = {s.id for s in rule.applicable_stages.all()}
        if stage_ids and tracker.current_stage_id not in stage_ids:
            continue
        out.append(rule)
    return out


def tracker_outlook(tracker, days):
    """The outlook strip for one crop tracker over the given forecast days."""
    rules_out = []
    for rule in _applicable_rules(tracker):
        flags = [day_meets_rule(rule, d) for d in days]
        alert_on, streak = None, 0
        for d, ok in zip(days, flags):
            streak = streak + 1 if ok else 0
            if streak >= rule.consecutive_days_required:
                alert_on = d["date"]
                break
        rules_out.append({
            "disease_id": rule.disease_id,
            "disease_name": rule.disease.name,
            "risk_level": rule.risk_level,
            "consecutive_days_required": rule.consecutive_days_required,
            "thresholds": {
                "humidity_min_percent": rule.humidity_min_percent,
                "rainfall_min_mm": rule.rainfall_min_mm,
                "temp_min_celsius": rule.temp_min_celsius,
                "temp_max_celsius": rule.temp_max_celsius,
            },
            "days": flags,
            "alert_on": alert_on,
            "advisory_text": rule.advisory_text,
            "source_citation": rule.source_citation,
        })
    rules_out.sort(key=lambda r: (r["alert_on"] is None, RISK_ORDER.get(r["risk_level"], 9)))
    alerting = [r["risk_level"] for r in rules_out if r["alert_on"]]
    highest = min(alerting, key=lambda lvl: RISK_ORDER.get(lvl, 9)) if alerting else None
    return {
        "tracker_id": tracker.id,
        "crop_id": tracker.crop_id,
        "crop_name": tracker.crop.name,
        "current_stage": tracker.current_stage.name if tracker.current_stage else None,
        "highest_risk": highest,
        "rules": rules_out,
    }
