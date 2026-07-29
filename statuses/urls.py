from django.urls import path
from .views import StatusListView, StatusDetailView

urlpatterns = [
    path('', StatusListView.as_view(), name='spare-status-list'),
    path('<int:id>/', StatusDetailView.as_view(), name='spare-status-detail'),
]
