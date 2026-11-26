from django.conf import settings
from django.db import models

from crops.models import CropStage, Disease, FarmerCropTracker, FarmingDiaryEntry, Crop


class SoilProfile(models.Model):
    """
    Soil context for a farmer's home location. Starts from ISRIC SoilGrids
    (modelled estimates, 0-5 cm) and can be overwritten with the farmer's
    own Soil Health Card readings, which are then never replaced by an
    automatic refresh.
    """

    class Source(models.TextChoices):
        SOILGRIDS = "soilgrids", "SoilGrids estimate"
        SOIL_HEALTH_CARD = "soil_health_card", "Soil Health Card"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="soil_profile")
    ph = models.FloatField(null=True, blank=True)
    clay_percent = models.FloatField(null=True, blank=True)
    sand_percent = models.FloatField(null=True, blank=True)
    organic_carbon_g_per_kg = models.FloatField(null=True, blank=True)
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.SOILGRIDS)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Soil for {self.user.username} ({self.get_source_display()})"


class BioProduct(models.Model):
    """
    One biological / organic disease-management option, exactly as a cited
    extension source describes it. One row per agent + method (seed
    treatment and foliar spray of the same agent are separate rows, because
    they apply at different stages and times).
    """

    class ProductType(models.TextChoices):
        FUNGAL = "fungal_biocontrol", "Fungal biocontrol agent"
        BACTERIAL = "bacterial_biocontrol", "Bacterial biocontrol agent"
        CONSORTIUM = "microbial_consortium", "Microbial consortium"
        BOTANICAL = "botanical", "Botanical"
        ORGANIC = "organic_amendment", "Organic amendment"

    class Method(models.TextChoices):
        SOIL = "soil_application", "Soil application"
        FOLIAR = "foliar_spray", "Foliar spray"
        SEED = "seed_treatment", "Seed treatment"
        ROOT_DIP = "root_dip", "Seedling root dip"

    name = models.CharField(max_length=150, unique=True)
    agent = models.CharField(max_length=200)
    product_type = models.CharField(max_length=25, choices=ProductType.choices)
    crop = models.ForeignKey(Crop, on_delete=models.CASCADE, related_name="bio_products")
    diseases = models.ManyToManyField(Disease, related_name="bio_products")
    # Empty = suitable at any stage (or the source gives a calendar season
    # instead -- see `months`).
    stages = models.ManyToManyField(CropStage, blank=True, related_name="bio_products")
    method = models.CharField(max_length=20, choices=Method.choices)
    dose = models.TextField(help_text="Dose exactly as the source states it.")
    timing = models.TextField(blank=True, help_text="When to apply, as the source states it.")
    # Comma-separated month numbers the source names as the application
    # season ("5,6,8,9" = May-June and Aug-Sep). Blank = no season stated.
    months = models.CharField(max_length=40, blank=True)
    cautions = models.TextField(blank=True)
    source_title = models.CharField(max_length=300)
    source_url = models.URLField(max_length=500)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def month_list(self):
        return [int(m) for m in self.months.split(",") if m.strip().isdigit()]

    def __str__(self):
        return self.name


class TreatmentRecord(models.Model):
    """A farmer applied something to a crop -- the start of an outcome follow-up."""

    class Origin(models.TextChoices):
        RECOMMENDATION = "recommendation", "From a recommendation"
        DIARY = "diary", "Logged in the farming diary"

    farmer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="treatments")
    tracker = models.ForeignKey(FarmerCropTracker, on_delete=models.SET_NULL, null=True, blank=True, related_name="treatments")
    disease = models.ForeignKey(Disease, on_delete=models.SET_NULL, null=True, blank=True, related_name="treatments")
    product = models.ForeignKey(BioProduct, on_delete=models.SET_NULL, null=True, blank=True, related_name="treatments")
    product_name = models.CharField(max_length=150)
    applied_on = models.DateField()
    scan = models.ForeignKey("scans.ScanHistory", on_delete=models.SET_NULL, null=True, blank=True, related_name="treatments")
    diary_entry = models.OneToOneField(FarmingDiaryEntry, on_delete=models.CASCADE, null=True, blank=True, related_name="treatment")
    origin = models.CharField(max_length=20, choices=Origin.choices, default=Origin.RECOMMENDATION)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-applied_on", "-id"]

    def __str__(self):
        return f"{self.product_name} on {self.applied_on} by {self.farmer.username}"


class OutcomeReport(models.Model):
    """The farmer's answer at a 7- or 14-day follow-up."""

    class Result(models.TextChoices):
        BETTER = "better", "Better"
        SAME = "same", "Same"
        WORSE = "worse", "Worse"
        NOT_SURE = "not_sure", "Not sure"

    class ExpertStatus(models.TextChoices):
        PENDING = "pending", "Not reviewed"
        CONFIRMED = "confirmed", "Confirmed by expert"
        REJECTED = "rejected", "Rejected by expert"

    DAY_CHOICES = [(7, "Day 7"), (14, "Day 14")]

    treatment = models.ForeignKey(TreatmentRecord, on_delete=models.CASCADE, related_name="outcomes")
    day = models.PositiveSmallIntegerField(choices=DAY_CHOICES)
    result = models.CharField(max_length=10, choices=Result.choices)
    note = models.CharField(max_length=300, blank=True)
    photo = models.ImageField(upload_to="outcomes/%Y/%m/", null=True, blank=True)
    photo_label = models.CharField(max_length=100, blank=True)
    photo_confidence = models.FloatField(null=True, blank=True)
    expert_status = models.CharField(max_length=10, choices=ExpertStatus.choices, default=ExpertStatus.PENDING)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["treatment", "day"], name="one_outcome_per_followup_day")]

    def __str__(self):
        return f"{self.treatment} - day {self.day}: {self.result}"
