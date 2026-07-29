from django.shortcuts import render
from .models import FilterHistory
from .serializers import FilterHistorySerializer
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from accounts.authentication import CustomTokenAuthentication


# Create your views here.
class CreateFilterHistory(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        user_id = request.data.get('user_id')
        table_name = request.data.get('table_name')
        page_size = request.data.get('page_size')
        columns_order = request.data.get('columns_order')
        filter_rec = FilterHistory.objects.filter(user_id=user_id, table_name=table_name).first()
        if filter_rec:
            filter_rec.user_id = user_id
            filter_rec.table_name = table_name
            filter_rec.page_size = page_size
            filter_rec.columns_order = columns_order
            filter_rec.save()
        else:
            filter_rec = FilterHistory()
            filter_rec.user_id = user_id
            filter_rec.table_name = table_name
            filter_rec.page_size = page_size
            filter_rec.columns_order = columns_order
            filter_rec.save()
        resp_data = FilterHistorySerializer(filter_rec)
        return Response(resp_data.data)

class FilterHistoryDetails(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        user_id = request.GET.get('user_id')
        table_name = request.GET.get('table_name')
        filter_rec = FilterHistory.objects.filter(user_id=user_id, table_name=table_name).first()
        resp_data = FilterHistorySerializer(filter_rec)
        return Response(resp_data.data)
