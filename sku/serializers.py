from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from dashboard.models import *
from .models import *
import logging
logger = logging.getLogger("debug")


class ProductSerializer(serializers.ModelSerializer):

    class Meta:
        model = Products
        fields = '__all__'


class SkuPartsSerializer(serializers.ModelSerializer):

    class Meta:
        model = SkuParts
        fields = '__all__'


class SkuContainerSerializer(serializers.ModelSerializer):

    class Meta:
        model = SkuContainer
        fields = '__all__'


class RmaSerializer(serializers.ModelSerializer):

    class Meta:
        model = Rma
        fields = '__all__'


class SkuTemplateSerializer(serializers.ModelSerializer):

    class Meta:
        model = SkuParts
        fields = ['id', 'template_name']


class SkuPartsEditSerializer(serializers.ModelSerializer):

    status = serializers.SerializerMethodField()
    date_resolved = serializers.SerializerMethodField()
    date_closed = serializers.SerializerMethodField()
    location = serializers.SerializerMethodField()
    quantity = serializers.SerializerMethodField()
    quantity_requested = serializers.SerializerMethodField()

    class Meta:
        model = SkuParts
        fields = ['id', 'sku', 'comments', 'user_created', 'date_updated', 'staff_username',
                  'status', 'date_resolved', 'date_closed', 'location', 'quantity', 'part_name',
                  'quantity_requested']

    def get_status(self , obj):

        try:
            part_status = SkuContainerStatus.objects.get(sku_parts=obj)
            return part_status.status
        except SkuContainerStatus.DoesNotExist:
            return None
            
    def get_date_resolved(self, obj):

        try:
            part_status = SkuContainerStatus.objects.get(sku_parts=obj)
            return part_status.date_resolved
        except SkuContainerStatus.DoesNotExist:
            return None

    def get_date_closed(self, obj):

        try:
            part_status = SkuContainerStatus.objects.get(sku_parts=obj)
            return part_status.date_closed
        except SkuContainerStatus.DoesNotExist:
            return None

    def get_location(self, obj):

        try:
            part_status = SkuContainerStatus.objects.get(sku_parts=obj)
            return part_status.location
        except SkuContainerStatus.DoesNotExist:
            return None

    def get_quantity(self, obj):
        return obj.product_name.available_sell_quantity

    def get_quantity_requested(self, obj):
        try:
            part_status = SkuContainerStatus.objects.get(sku_parts=obj)
            return part_status.quantity_requested
        except SkuContainerStatus.DoesNotExist:
            return None


class PartControllerSerializer(serializers.ModelSerializer):

    class Meta:
        model = SkuParts
        fields = '__all__'
