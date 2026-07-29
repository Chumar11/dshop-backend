from django.urls import path
from .views import *

urlpatterns = [
path('createhistory/',  CreateFilterHistory.as_view()),
path('gethistory/',  FilterHistoryDetails.as_view()),
]