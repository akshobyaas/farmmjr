from django.db import models


class ServicePlace(models.Model):
    """A farm service in Karnataka, saved so Nearby Services answers quickly
    and keeps working when the public OpenStreetMap servers are down.

    Filled by `manage.py load_service_places`; the team can add more by hand
    in the admin (source "manual"), and loading never touches those."""

    class Source(models.TextChoices):
        OSM = "osm", "OpenStreetMap"
        OFFICIAL = "official", "Government listing"
        MANUAL = "manual", "Added by hand"

    external_id = models.CharField(
        max_length=80, unique=True, null=True, blank=True,
        help_text="Identifies the entry in the saved data files. Leave empty when adding by hand.",
    )
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=60)
    lat = models.FloatField()
    lon = models.FloatField()
    address = models.CharField(max_length=300, blank=True)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["lat", "lon"])]

    def __str__(self):
        return f"{self.name} ({self.category})"
