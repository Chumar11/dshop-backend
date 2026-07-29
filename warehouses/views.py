from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from accounts.authentication import CustomTokenAuthentication
from .models import Warehouse
from .serializers import WarehouseSerializer

class WarehouseListView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    warehouse_serializer = WarehouseSerializer

    def get(self, request):
        warehouse_list = Warehouse.objects.all()

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page')
        if per_page:
            paginator.page_size = int(per_page)
        else:
            paginator.page_size = 25

        if not warehouse_list:
            return Response({'status': False, 'message': "No Data Found", 'data': []}, status=status.HTTP_404_NOT_FOUND)

        result_page = paginator.paginate_queryset(warehouse_list, request)
        warehouse_list = self.warehouse_serializer(result_page, many=True).data

        return Response({
            'status': True,
            'message': "Data Fetched Successfully",
            'data': warehouse_list
        }, status=status.HTTP_200_OK)

    def post(self, request):
        warehouse_name = request.data.get('warehouse_name')
        if not warehouse_name:
            return Response({'status': False, 'message': 'Warehouse name is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        if Warehouse.objects.filter(warehouse_name=warehouse_name).exists():
            return Response({'status': False, 'message': 'Warehouse already exists'}, status=status.HTTP_400_BAD_REQUEST)

        warehouse = Warehouse.objects.create(warehouse_name=warehouse_name)
        warehouse_data = self.warehouse_serializer(warehouse).data
        return Response({'status': True, 'message': 'Warehouse added successfully', 'data': warehouse_data}, status=status.HTTP_201_CREATED)


class WarehouseDetailView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    warehouse_serializer = WarehouseSerializer

    def get(self, request, id):
        try:
            warehouse_obj = Warehouse.objects.get(id=id)
            serializer = WarehouseSerializer(warehouse_obj)
            return Response({'status': True, 'message': 'Warehouse Fetched Successfully', 'data': serializer.data}, status=status.HTTP_200_OK)
        except Warehouse.DoesNotExist:
            return Response({'status': False, 'message': 'Warehouse not found'}, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id):
        warehouse_name = request.data.get('warehouse_name')

        if not warehouse_name:
            # Fallback to check if FE sends 'new_name'
            warehouse_name = request.data.get('new_name')
        if not warehouse_name:
            return Response({'status': False, 'message': 'Warehouse name is required'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            if Warehouse.objects.filter(warehouse_name=warehouse_name).exclude(id=id).exists():
                return Response({'status': False, 'message': 'Warehouse name already exists'}, status=status.HTTP_400_BAD_REQUEST)

            warehouse_obj = Warehouse.objects.get(id=id)
            warehouse_obj.warehouse_name = warehouse_name
            warehouse_obj.save()
            warehouse_data = self.warehouse_serializer(warehouse_obj).data
            return Response({'status': True, 'message': 'Warehouse updated successfully', 'data': warehouse_data}, status=status.HTTP_200_OK)
        except Warehouse.DoesNotExist:
            return Response({'status': False, 'message': 'Warehouse not found'}, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, id):
        try:
            warehouse_obj = Warehouse.objects.get(id=id)

            if not warehouse_obj:
                return Response({'status': False, 'message': 'Warehouse not found'}, status=status.HTTP_404_NOT_FOUND)

            warehouse_obj.delete()
            return Response({'status': True, 'message': 'Warehouse Deleted successfully'}, status=status.HTTP_200_OK)
        except Warehouse.DoesNotExist:
            return Response({'status': False, 'message': 'Warehouse not found'}, status=status.HTTP_404_NOT_FOUND)
