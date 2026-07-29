from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser

from urllib import parse
from accounts.authentication import CustomTokenAuthentication
from django.core.files.storage import default_storage

import logging
from urllib import parse
from .utils import handle_uploaded_file, handle_file_delete, handle_component_file_delete

logger = logging.getLogger('debug')
import pytz

tz = pytz.timezone('Australia/Brisbane')

# Create your views here.

class RmaFileUpload(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    parser_classes = (MultiPartParser,)

    def post(self, request):
        image_type = request.data.get("image_type")
        name = request.data.get("name")
        f = request.FILES['file']
        filepath = handle_uploaded_file(name, f, image_type, request)
        file_url = parse.unquote(default_storage.url(filepath))
        # print(dir(f))
        return Response({"path": file_url, "name": name})


class RmaFileDelete(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            print(request.data)
            image_type = request.data.get("data").get("image_type")
            file_name_list = request.data.get("data").get("file_name_list")
            component_delete = request.data.get("data").get("component_delete", False)
            if not component_delete:
                if image_type and len(file_name_list) > 0:
                    handle_file_delete(image_type, file_name_list)
                    return Response({"data": {
                        "message": "Files deleted successfully"
                    },
                        "success": 1
                    })
                else:
                    return Response({"data": {
                        "message": "Not uploaded files"
                    },
                        "success": 0
                    }, status=status.HTTP_400_BAD_REQUEST)
            else:
                if image_type and len(file_name_list) > 0:
                    handle_component_file_delete(image_type, file_name_list)
                    return Response({"data": {
                        "message": "Files deleted successfully"
                    },
                        "success": 1
                    })
                else:
                    return Response({"data": {
                        "message": "Not uploaded files"
                    },
                        "success": 0
                    }, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            print(str(e))
            return Response({
                'data': {
                    'message': str(e),
                },
                "success": 0
            }, status=status.HTTP_400_BAD_REQUEST)

