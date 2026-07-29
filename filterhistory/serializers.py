from rest_framework.serializers import ModelSerializer
from .models import FilterHistory


class FilterHistorySerializer(ModelSerializer):

    class Meta:
        model = FilterHistory
        fields = '__all__'
