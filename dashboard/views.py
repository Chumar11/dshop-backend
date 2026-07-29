from django.shortcuts import render
from rest_framework.views import APIView

# Create your views here.

class DashboardAPIView(APIView):

    def get(self, request):
        return render(request, 'home.html')