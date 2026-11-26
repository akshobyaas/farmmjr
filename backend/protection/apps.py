from django.apps import AppConfig


class ProtectionConfig(AppConfig):
    """
    The crop-protection loop built on top of the existing risk engine:
    Part A (risk map, 5-day outlook, scan surveillance, soil), Part B
    (biological product recommender) and Part C (treatment outcomes that
    feed back into Part B, plus expert review).
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "protection"

    def ready(self):
        from . import signals  # noqa: F401  (connects the diary hook)
