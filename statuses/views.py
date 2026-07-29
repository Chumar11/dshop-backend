from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from accounts.authentication import CustomTokenAuthentication
from .models import SpareStatus
from .serializers import StatusSerializer

class StatusListView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    status_serializer = StatusSerializer

    def get(self, request):
        statuses = SpareStatus.objects.all()

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page')
        if per_page:
            paginator.page_size = int(per_page)
        else:
            paginator.page_size = 25

        if not statuses:
            return Response({'status': False, 'message': "No Data Found", 'data': []}, status=status.HTTP_404_NOT_FOUND)

        result_page = paginator.paginate_queryset(statuses, request)
        status_list = self.status_serializer(result_page, many=True).data

        return Response({'status': True,
            'message': "Data Fetched Successfully",
            'data': {
                'status_list': status_list,
                'total_records': len(status_list),
                'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                'next': paginator.get_next_link(),
                'previous': paginator.get_previous_link(),
            }
        }, status=status.HTTP_200_OK)

    def post(self, request):
        name = request.data.get('status_name')
        if not name:
            return Response({'status': False, 'message': 'Status name is required'}, status=status.HTTP_400_BAD_REQUEST)

        if SpareStatus.objects.filter(status_name=name).exists():
            return Response({'status': False, 'message': 'Status already exists'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            status_obj = SpareStatus.objects.create(status_name=name)
            status_data = self.status_serializer(status_obj).data
            return Response({'status': True, 'message': 'Status added successfully', 'data': status_data}, status=status.HTTP_201_CREATED)
        except Exception as e:
            return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class StatusDetailView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    status_serializer = StatusSerializer

    def get(self, request, id):
        try:
            status_obj = SpareStatus.objects.get(id=id)
            serializer = self.status_serializer(status_obj)
            return Response({'status': True, 'message': 'Status Fetched Successfully', 'data': serializer.data}, status=status.HTTP_200_OK)
        except SpareStatus.DoesNotExist:
            return Response({'status': False, 'message': 'Status not found'}, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id):
        status_name = request.data.get('status_name')

        if not status_name:
            return Response({'status': False, 'message': 'Status Name is required'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            if SpareStatus.objects.filter(status_name=status_name).exclude(id=id).exists():
                return Response({'status': False, 'message': 'Status name already exists'}, status=status.HTTP_400_BAD_REQUEST)

            status_obj = SpareStatus.objects.get(id=id)
            status_obj.status_name = status_name
            status_obj.save()
            status_data = self.status_serializer(status_obj).data
            return Response({'status': True, 'message': 'Status updated successfully', 'data': status_data}, status=status.HTTP_200_OK)
        except SpareStatus.DoesNotExist:
            return Response({'status': False, 'message': 'Status not found'}, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, id):
        try:
            status_obj = SpareStatus.objects.get(id=id)

            if not status_obj:
                return Response({'status': False, 'message': 'Status not found'}, status=status.HTTP_404_NOT_FOUND)

            status_obj.delete()
            return Response({'status': True, 'message': 'Status Deleted successfully'}, status=status.HTTP_200_OK)
        except SpareStatus.DoesNotExist:
            return Response({'status': False, 'message': 'Status not found'}, status=status.HTTP_404_NOT_FOUND)
