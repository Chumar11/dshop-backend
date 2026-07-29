from django.urls import path
from .views import WarehouseListView, WarehouseDetailView

urlpatterns = [
    path('', WarehouseListView.as_view(), name='warehouse-list'),
    path('<int:id>/', WarehouseDetailView.as_view(), name='warehouse-detail'),
]
