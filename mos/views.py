import logging
import pytz

from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny, IsAdminUser

from accounts.authentication import CustomTokenAuthentication

from .models import IPWhitelist
from .serializers import (
    IPSerializer
)

tz = pytz.timezone('Australia/Brisbane')
logger = logging.getLogger("debug")


def get_client_ip(request):
    """
    Get client IP safely.
    If app is behind nginx / load balancer, X-Forwarded-For may contain real client IP.
    """
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def is_ip_whitelisted(request):
    ip_address = get_client_ip(request)
    return IPWhitelist.objects.filter(ip_address=ip_address).exists()


class IPWhitelistRequiredMixin:
    """
    Reusable helper for APIs that must only be accessed from whitelisted IPs.
    """

    def validate_whitelisted_ip(self, request):
        ip_address = get_client_ip(request)
        if not IPWhitelist.objects.filter(ip_address=ip_address).exists():
            return Response(
                {
                    "data": {
                        "message": "IP Not Allowed",
                        "ip": ip_address,
                    },
                    "success": 0,
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        return None


class WhitelistedIPView(APIView):
    """
    CRUD for IP whitelist

    GET    /mos-whitelist-ip/         -> list
    GET    /mos-whitelist-ip/<id>/    -> retrieve
    POST   /mos-whitelist-ip/         -> create
    PUT    /mos-whitelist-ip/<id>/    -> full update
    PATCH  /mos-whitelist-ip/<id>/    -> partial update
    DELETE /mos-whitelist-ip/<id>/    -> delete
    """
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = [IsAuthenticated]
    ip_serializer = IPSerializer

    def get(self, request, id=None):
        try:
            if id is not None:
                obj = get_object_or_404(IPWhitelist, id=id)
                return Response({
                    "data": self.ip_serializer(obj).data,
                    "message": "success",
                    "success": 1,
                })

            queryset = IPWhitelist.objects.all().order_by("-id")
            data = self.ip_serializer(queryset, many=True).data
            return Response({
                "data": data,
                "message": "success",
                "success": 1,
            })

        except Exception as e:
            logger.debug(f"Whitelist GET error: {e}")
            return Response({
                "message": str(e),
                "success": 0,
            }, status=status.HTTP_400_BAD_REQUEST)

    def post(self, request):
        try:
            serializer = self.ip_serializer(data=request.data)
            if serializer.is_valid():
                ip_address = serializer.validated_data["ip_address"]

                if IPWhitelist.objects.filter(ip_address=ip_address).exists():
                    return Response({
                        "data": {
                            "message": "IP already exists"
                        },
                        "success": 0,
                    }, status=status.HTTP_400_BAD_REQUEST)

                obj = serializer.save()

                return Response({
                    "data": self.ip_serializer(obj).data,
                    "message": "IP Added Successfully",
                    "success": 1,
                }, status=status.HTTP_201_CREATED)

            return Response({
                "data": {
                    "message": serializer.errors
                },
                "success": 0,
            }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.debug(f"Whitelist POST error: {e}")
            return Response({
                "message": str(e),
                "success": 0,
            }, status=status.HTTP_400_BAD_REQUEST)

    def put(self, request, id):
        try:
            obj = get_object_or_404(IPWhitelist, id=id)
            serializer = self.ip_serializer(obj, data=request.data)

            if serializer.is_valid():
                serializer.save()
                return Response({
                    "data": serializer.data,
                    "message": "IP Updated Successfully",
                    "success": 1,
                })

            return Response({
                "data": {
                    "message": serializer.errors
                },
                "success": 0,
            }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.debug(f"Whitelist PUT error: {e}")
            return Response({
                "message": str(e),
                "success": 0,
            }, status=status.HTTP_400_BAD_REQUEST)

    def patch(self, request, id):
        try:
            obj = get_object_or_404(IPWhitelist, id=id)
            serializer = self.ip_serializer(obj, data=request.data, partial=True)

            if serializer.is_valid():
                serializer.save()
                return Response({
                    "data": serializer.data,
                    "message": "IP Updated Successfully",
                    "success": 1,
                })

            return Response({
                "data": {
                    "message": serializer.errors
                },
                "success": 0,
            }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.debug(f"Whitelist PATCH error: {e}")
            return Response({
                "message": str(e),
                "success": 0,
            }, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, id):
        try:
            obj = get_object_or_404(IPWhitelist, id=id)
            obj.delete()
            return Response({
                "message": "IP Deleted Successfully",
                "success": 1,
            }, status=status.HTTP_200_OK)

        except Exception as e:
            logger.debug(f"Whitelist DELETE error: {e}")
            return Response({
                "message": str(e),
                "success": 0,
            }, status=status.HTTP_400_BAD_REQUEST)

