"""
Part B -- rule-based, explainable biological product recommender.

Deliberately not machine learning: every point of a product's score comes
from a stated reason the farmer can read (stage, season, other farmers'
outcomes), and every product carries the source its dose came from.

Scoring:
  base 50
  +15  the source names the crop's current stage
  +20  this month is in the source's application season
  -10  this month is outside that season
  +(rate - 0.5) x 40  farmers' outcomes, only from MIN_REPORTS reports up
Products for another stage are excluded outright. Soil data is not used:
none of the cited sources gives soil limits for these products.
"""
import datetime

from .evidence import MIN_REPORTS, success_stats
from .models import BioProduct

TOP_N = 3
MONTH_NAMES = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _driest_day(forecast_days):
    """Earliest day with the least rain -- a general precaution for sprays."""
    if not forecast_days:
        return None
    return min(forecast_days, key=lambda d: (d["rainfall_mm"], d["date"]))["date"]


def recommend(disease, stage=None, today=None, forecast_days=None):
    today = today or datetime.date.today()
    products = list(
        BioProduct.objects.filter(diseases=disease, is_active=True).prefetch_related("stages").distinct()
    )
    stats = success_stats(products, disease)
    spray_day = _driest_day(forecast_days)

    scored = []
    for p in products:
        stage_ids = {s.id for s in p.stages.all()}
        if stage is not None and stage_ids and stage.id not in stage_ids:
            continue
        score, reasons = 50.0, []
        if stage is not None and stage.id in stage_ids:
            score += 15
            reasons.append(f"Recommended for your crop's current stage ({stage.name}).")
        months = p.month_list()
        if months:
            season = ", ".join(MONTH_NAMES[m] for m in months)
            if today.month in months:
                score += 20
                reasons.append(f"This is the application season ({season}).")
            else:
                score -= 10
                reasons.append(f"Outside the usual application season ({season}).")
        ev = stats[p.id]
        if ev["rate"] is not None:
            score += (ev["rate"] - 0.5) * 40
            reasons.append(f"{ev['better']} of {ev['reports']} farmers who used it reported improvement.")
        else:
            reasons.append(f"Not enough farmer reports yet (needs {MIN_REPORTS}).")
        best_day = spray_day if p.method == BioProduct.Method.FOLIAR else None
        if best_day:
            reasons.append(f"Driest forecast day for spraying: {best_day} (general precaution, not from the source).")
        scored.append((score, p, reasons, ev, best_day))

    scored.sort(key=lambda s: (-s[0], s[1].name))
    return [
        {
            "id": p.id,
            "name": p.name,
            "agent": p.agent,
            "product_type": p.product_type,
            "method": p.method,
            "dose": p.dose,
            "timing": p.timing,
            "cautions": p.cautions,
            "source_title": p.source_title,
            "source_url": p.source_url,
            "score": round(score, 1),
            "reasons": reasons,
            "evidence": ev,
            "best_day": best_day,
        }
        for score, p, reasons, ev, best_day in scored[:TOP_N]
    ]
