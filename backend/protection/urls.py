from django.urls import path

from .views_outcomes import (
    FollowUpListView, OutcomeCreateView, SeasonSummaryView, TreatmentListCreateView,
)
from .views_products import ProductRecommendView
from .views_review import (
    ReviewDiseaseListView, ReviewOutcomeDetailView, ReviewOutcomeListView, ReviewScanDetailView, ReviewScanListView,
)
from .views_risk import RiskMapView, RiskOutlookView
from .views_soil import SoilView

urlpatterns = [
    path('risk/outlook/', RiskOutlookView.as_view(), name='risk-outlook'),
    path('risk/map/', RiskMapView.as_view(), name='risk-map'),
    path('soil/', SoilView.as_view(), name='soil'),
    path('products/recommend/', ProductRecommendView.as_view(), name='product-recommend'),
    path('treatments/', TreatmentListCreateView.as_view(), name='treatment-list'),
    path('treatments/followups/', FollowUpListView.as_view(), name='treatment-followups'),
    path('treatments/<int:pk>/outcomes/', OutcomeCreateView.as_view(), name='treatment-outcomes'),
    path('treatments/season/<int:tracker_id>/', SeasonSummaryView.as_view(), name='season-summary'),
    path('review/outcomes/', ReviewOutcomeListView.as_view(), name='review-outcomes'),
    path('review/outcomes/<int:pk>/', ReviewOutcomeDetailView.as_view(), name='review-outcome-detail'),
    path('review/diseases/', ReviewDiseaseListView.as_view(), name='review-diseases'),
    path('review/scans/', ReviewScanListView.as_view(), name='review-scans'),
    path('review/scans/<int:pk>/', ReviewScanDetailView.as_view(), name='review-scan-detail'),
]
