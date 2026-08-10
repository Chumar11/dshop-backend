"""
URL configuration for dshopdash project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import path, include
from users import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home_view, name='home'),

    # path('accounts/', include('users.urls')),
    path('accounts/', include('accounts.urls', namespace='accounts')),
    path('accounts/', include('django.contrib.auth.urls')), 
    path('ai/', include('ai_assistant.urls', namespace='ai_assistant')),
    path('dashboard/', include('dashboard.urls', namespace='dashboard')),
    path('sku/', include('sku.urls', namespace='sku')),
    path('spareparts/', include('spare_parts.urls')),
    path('warehouses/', include('warehouses.urls')),
    path('statuses/', include('statuses.urls')),
    path('mos/', include('mos.urls')),

    # ~~~~~~~~~~~~~~ Filter History ~~~~~~~~~~~~~~~~~
    path('filter-api/', include('filterhistory.urls')),
    path('rma/', include('rma.urls'))
]

if settings.DEBUG and settings.STORAGE_PROVIDER == "local":
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
