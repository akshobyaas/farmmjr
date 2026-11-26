"""
Part C feeding Part B -- how often a product actually helped, per disease.

Each treatment counts once: its day-14 answer if the farmer gave one,
otherwise its day-7 answer. "Not sure" answers and answers an expert
rejected are left out. The rate is shrunk towards 50% -- (better + 2) /
(reports + 4) -- so two lucky reports cannot make a product look perfect,
and the recommender only uses it from MIN_REPORTS reports up.
"""
from .models import OutcomeReport

MIN_REPORTS = 5


def success_stats(products, disease):
    """{product_id: {"reports", "better", "rate" (None below MIN_REPORTS)}}."""
    ids = [p.id for p in products]
    stats = {pid: {"reports": 0, "better": 0, "rate": None} for pid in ids}
    outcomes = (
        OutcomeReport.objects
        .filter(treatment__product_id__in=ids, treatment__disease=disease)
        .exclude(result=OutcomeReport.Result.NOT_SURE)
        .exclude(expert_status=OutcomeReport.ExpertStatus.REJECTED)
        .values("treatment_id", "treatment__product_id", "day", "result")
    )
    latest = {}
    for o in outcomes:
        current = latest.get(o["treatment_id"])
        if current is None or o["day"] > current["day"]:
            latest[o["treatment_id"]] = o
    for o in latest.values():
        s = stats[o["treatment__product_id"]]
        s["reports"] += 1
        s["better"] += o["result"] == OutcomeReport.Result.BETTER
    for s in stats.values():
        if s["reports"] >= MIN_REPORTS:
            s["rate"] = (s["better"] + 2) / (s["reports"] + 4)
    return stats
