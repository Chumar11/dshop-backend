from django.urls import path

from .views import (
    AIHealthAPIView,
    InventorySearchAPIView,
    PartImageAnalysisAPIView,
    RMASummaryAPIView,
)

app_name = "ai_assistant"

urlpatterns = [
    path("health/", AIHealthAPIView.as_view(), name="health"),
    path("inventory-search/", InventorySearchAPIView.as_view(), name="inventory-search"),
    path("rma-summary/", RMASummaryAPIView.as_view(), name="rma-summary"),
    path("part-image-analysis/", PartImageAnalysisAPIView.as_view(), name="part-image-analysis"),
]
