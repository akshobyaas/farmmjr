"""
Part C -- a spraying entry in the farming diary is a treatment too.

When a diary entry has "did spraying" ticked and a product name, a
TreatmentRecord (origin=diary) is kept in step with it, so the farmer gets
the same 7/14-day follow-up as for a recommended product. The product is
matched to the catalogue by name, ignoring case; anything else is kept as
free text. A treatment that already has an outcome is never deleted.
"""
from django.db.models.signals import post_save
from django.dispatch import receiver

from crops.models import FarmingDiaryEntry

from .models import BioProduct, TreatmentRecord


@receiver(post_save, sender=FarmingDiaryEntry, dispatch_uid="protection_diary_treatment")
def sync_diary_treatment(sender, instance, raw=False, **kwargs):
    if raw:  # loaddata
        return
    name = (instance.product_name or "").strip()
    existing = TreatmentRecord.objects.filter(diary_entry=instance).first()

    if not (instance.did_spraying and name):
        if existing and not existing.outcomes.exists():
            existing.delete()
        return

    product = BioProduct.objects.filter(name__iexact=name, crop=instance.tracker.crop_id).first()
    fields = {
        "farmer_id": instance.tracker.farmer_id,
        "tracker_id": instance.tracker_id,
        "product": product,
        "product_name": product.name if product else name,
        "applied_on": instance.entry_date,
        "origin": TreatmentRecord.Origin.DIARY,
    }
    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        existing.save()
    else:
        TreatmentRecord.objects.create(diary_entry=instance, **fields)
