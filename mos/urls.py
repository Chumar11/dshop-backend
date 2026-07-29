from django.urls import path
from .views import WhitelistedIPView

urlpatterns = [
    # IP whitelist CRUD
    path('mos-whitelist-ip/', WhitelistedIPView.as_view(), name='mos-whitelist-ip-list-create'),
    path('mos-whitelist-ip/<int:id>/', WhitelistedIPView.as_view(), name='mos-whitelist-ip-detail'),
]