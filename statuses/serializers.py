from rest_framework import serializers
from .models import SpareStatus

class StatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = SpareStatus
        fields = '__all__'
