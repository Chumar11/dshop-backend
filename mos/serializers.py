from rest_framework import serializers
from .models import IPWhitelist

class IPSerializer(serializers.ModelSerializer):
    class Meta:
        model = IPWhitelist
        fields = ['id', 'ip_address']
