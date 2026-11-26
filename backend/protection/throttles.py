from rest_framework.throttling import UserRateThrottle


class ProtectionRateThrottle(UserRateThrottle):
    """Per-user limit for the risk map, recommender and outcome endpoints."""
    scope = "protection"
