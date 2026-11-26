"""
Export expert-labelled scan photos as a training set for the next CNN
version: <out>/<crop>/<disease>/scan_<id>.<ext> plus manifest.csv.
No farmer identity or location is written.
"""
import csv
import re
import shutil
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils.dateparse import parse_date

from scans.models import ScanHistory


def _safe(name):
    return re.sub(r"[^\w\-]+", "_", name).strip("_") or "unknown"


class Command(BaseCommand):
    help = "Copy expert-labelled scan images into a crop/disease folder tree for retraining."

    def add_arguments(self, parser):
        parser.add_argument("--out", required=True, help="Output folder (created if missing).")
        parser.add_argument("--since", help="Only scans reviewed on or after this date (YYYY-MM-DD).")

    def handle(self, *args, out, since=None, **options):
        out_dir = Path(out)
        out_dir.mkdir(parents=True, exist_ok=True)
        scans = (ScanHistory.objects.filter(expert_label__isnull=False).exclude(image="")
                 .select_related("expert_label__crop", "predicted_disease").order_by("id"))
        if since:
            day = parse_date(since)
            if day is None:
                self.stderr.write("--since must be YYYY-MM-DD")
                return
            scans = scans.filter(expert_reviewed_at__date__gte=day)

        rows, missing = [], 0
        for scan in scans:
            crop, disease = scan.expert_label.crop.name, scan.expert_label.name
            ext = Path(scan.image.name).suffix.lower() or ".jpg"
            target = out_dir / _safe(crop) / _safe(disease) / f"scan_{scan.id}{ext}"
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with scan.image.open("rb") as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            except (FileNotFoundError, OSError):
                missing += 1
                continue
            rows.append({
                "file": str(target.relative_to(out_dir)),
                "crop": crop,
                "disease": disease,
                "model_prediction": scan.predicted_disease.name if scan.predicted_disease else "",
                "model_confidence": "" if scan.confidence is None else f"{scan.confidence:.3f}",
                "reviewed_at": scan.expert_reviewed_at.isoformat() if scan.expert_reviewed_at else "",
            })

        with open(out_dir / "manifest.csv", "w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["file", "crop", "disease", "model_prediction",
                                                    "model_confidence", "reviewed_at"])
            writer.writeheader()
            writer.writerows(rows)
        self.stdout.write(f"Exported {len(rows)} labelled images to {out_dir} ({missing} image files missing).")
