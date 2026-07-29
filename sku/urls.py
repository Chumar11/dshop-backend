from django.urls import path
from .views import SkuListView, NewSkuView, CreateSkuTemplateView, CreateSkuContainerView, CreateSkuPartView

app_name = 'sku'

urlpatterns = [
    path('sku-list/', SkuListView.as_view(), name='sku-list'),
    # path('sku-list-api/', SkuListAPIView.as_view(), name='sku-list-api/'),
    path('new/', NewSkuView.as_view(), name='new-sku'),
    path('create-sku-template/', CreateSkuTemplateView.as_view(), name='create-sku-template'),
    path('create-sku-container/', CreateSkuContainerView.as_view(), name='create-sku-container'),
    path('create-sku-part/', CreateSkuPartView.as_view(), name='create-sku-part'),
]
