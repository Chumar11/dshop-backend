import uuid, io
from PIL import Image
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.shortcuts import render, redirect
from .forms import ContainerForm

from urllib import parse
from urllib.parse import urlparse

from django.utils import timezone
import json, pdb
from operator import itemgetter

import pytz
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission, User
from django.db.models.functions import Lower, Concat
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from django.db.models import Q, Value, ExpressionWrapper, CharField, Count, Avg, Max, Sum, F, Func, CharField
from accounts.authentication import CustomTokenAuthentication
from dashboard.models import Logs #, ContainerTable
from dshopdash.storage_utils import delete_storage_object, normalize_storage_name
from .models import SpareParts, SpareTemplates, SparePartSettings, SparePartsTracker, SpareContainerReport, \
    SparePartTrendReport, ContainerStatusTimeTracking, SKUPartsReleaseSettings, SparePartReportData,SparePartFiles,SpareContainerFiles
# from .pagination import CustomSpareContainerReportPagination
from .serializers import *
# from .permissions import IsSparePartTrendReportUser
from django.http import JsonResponse, HttpResponse, HttpResponseServerError, HttpResponseBadRequest

User = get_user_model()
tz = pytz.timezone('Australia/Brisbane')
import datetime
from datetime import datetime, timedelta
import logging

logger = logging.getLogger('debug')

# Generate part id
def generate_part_id():
    try:
        part_result = SpareParts.objects.filter(spare_type="SKU_PART", part_id__isnull=False).latest('part_id')
        if part_result:
            current_id = part_result.part_id
            if current_id:
                part_id = current_id + 1
            else:
                part_id = 1
        else:
            part_id = 1
        return part_id
    except SpareParts.DoesNotExist:
        part_id = 1
    return part_id

def compress_image(file, size=(300, 300)):
    """
    Compress image and return a BytesIO object.
    """
    try:
        img = Image.open(file)
        if img.mode != 'RGB':
            img = img.convert('RGB')
        img.thumbnail(size)
        thumb_io = io.BytesIO()
        img.save(thumb_io, format='JPEG', quality=85)
        thumb_io.seek(0)
        return thumb_io
    except Exception as e:
        logger.error(f"Compression failed: {str(e)}")
        return None

def generate_s3_image_key(file, part_id, prefix="spareparts", s3_key=None, generate_thumb=False):
    """
    Save a Django File or BytesIO with the configured default storage.
    If generate_thumb=True and file is an image, generates and uploads a thumbnail,
    returning a tuple (original_key, thumbnail_key).
    Otherwise returns just original_key string.
    """
    # Read content into memory once to avoid I/O closed file errors
    if hasattr(file, 'seek'):
        file.seek(0)
    
    # If it's a Django UploadedFile or similar, we read it. If it's already BytesIO, it works too.
    if hasattr(file, 'read'):
        content = file.read()
    else:
        content = file # Assume it's already bytes/content

    # Determine original key if not provided
    if not s3_key:
        filename = getattr(file, 'name', 'unnamed_file').replace(" ", "_")
        unique = uuid.uuid4().hex
        s3_key = f"{prefix}/{part_id}/{unique}_{filename}"

    # Handle content_type
    content_type = getattr(file, 'content_type', 'application/octet-stream')
    if not content_type or content_type == 'application/octet-stream':
        # Fallback for BytesIO or unknown
        if s3_key.lower().endswith(('.jpg', '.jpeg')): content_type = 'image/jpeg'
        elif s3_key.lower().endswith('.png'): content_type = 'image/png'
        elif s3_key.lower().endswith('.gif'): content_type = 'image/gif'

    # Save the original through Django's selected storage provider.
    s3_key = default_storage.save(s3_key, ContentFile(content))

    thumbnail_key = None
    if generate_thumb and content_type.startswith('image/') and 'svg' not in content_type:
        try:
            thumb_io = compress_image(io.BytesIO(content))
            if thumb_io:
                # Determine thumb key naming convention
                filename = s3_key.split('/')[-1]
                name_parts = filename.rsplit('.', 1)
                if len(name_parts) > 1:
                    thumb_filename = f"{name_parts[0]}_thumb.{name_parts[1]}"
                else:
                    thumb_filename = f"{filename}_thumb"

                # Thumb is in same directory as original
                thumb_key = "/".join(s3_key.split('/')[:-1]) + "/" + thumb_filename

                thumbnail_key = default_storage.save(
                    thumb_key,
                    ContentFile(thumb_io.getvalue()),
                )
        except Exception as e:
            logger.error(f"Thumbnail generation/upload failed for {s3_key}: {str(e)}")

    if generate_thumb:
        return s3_key, thumbnail_key

    return s3_key

def normalize_image_key(value: str) -> str:
    return normalize_storage_name(value)


# Create Spare part type sku
class CreateSparePartSkuAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    sparepart_serializer = SparePartsSerializer

    def post(self, request):
        data = request.data
        template_id = data.get("template_id")
        date = timezone.now()

        part_images = request.FILES.getlist('part_image') if request.FILES else []
        s3_keys = data.getlist("part_image", []) if not part_images else []

        if isinstance(s3_keys, str):
            raw = s3_keys.strip()
            if raw.startswith("[") and raw.endswith("]"):
                try:
                    s3_keys = json.loads(raw)
                except:
                    s3_keys = [raw]
            else:
                s3_keys = [raw]
        elif not isinstance(s3_keys, list):
            s3_keys = []

        part_length = data.get("part_length") or None
        part_height = data.get("part_height") or None
        part_width  = data.get("part_width") or None
        part_weight = data.get("part_weight") or None
        part_name   = data.get("part_name")
        quantity    = data.get("quantity") or None
        sku         = data.get("sku")

        try:
            SpareParts.objects.get(sku=sku)
            return Response({'status': False, 'message': "Spare Part already exists with this SKU"}, status=status.HTTP_400_BAD_REQUEST)
        except SpareParts.DoesNotExist:
            spare_part = SpareParts.objects.create(
                part_name=part_name, user_created=request.user, date_created=date,
                spare_type="SKU_PART", part_length=part_length, part_width=part_width,
                part_height=part_height, part_weight=part_weight, quantity=quantity,
                template_id=template_id, sku=sku, part_id=generate_part_id()
            )
            # Multiple Image Save ---------- uploaded files
            if part_images:
                for image in part_images:
                    image_key, _ = generate_s3_image_key(image, spare_part.id, prefix="sparepart-files", generate_thumb=True)
                    PartsImages.objects.create(part=spare_part, part_image=image_key, user=request.user, date_created=date)

                Logs(
                    log=f'| Spare_Parts_PID_{spare_part.id} | User - {request.user} | Action - Part Image Added | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                    event={"Part Name": part_name, "Image Name": image.name, "Quantity": quantity, "SKU": sku},
                    item_id=f"PID_{spare_part.id}"
                ).save()

            if s3_keys:
                # Multiple Image Save ---------- Presigned uploaded S3 keys
                for key in s3_keys:
                    image_key = normalize_image_key(key)
                    PartsImages.objects.create(part=spare_part, part_image=image_key, user=request.user, date_created=date)
                    Logs(
                        log=f'| Spare_Parts_PID_{spare_part.id} | User - {request.user} | Action - Part Image Added | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                        event={"Part Name": part_name, "Image Name": image_key, "Quantity": quantity, "SKU": sku},item_id=f"PID_{spare_part.id}"
                    ).save()

            Logs(
                log=f'| Spare_Parts_PID_{spare_part.id} | User - {request.user} | Action - Part Created | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={"Part Name": part_name, "Part Length": part_length, "Part Width": part_width, "Part Weight": part_weight, "Quantity": quantity, "SKU": sku,},
                item_id=f"PID_{spare_part.id}"
            ).save()

            return Response({
                'status': True,
                'message': 'Spare Part Created Successfully',
                'data': self.sparepart_serializer(instance=spare_part).data
            }, status=status.HTTP_201_CREATED)


# Spare Part Controller List View
class PartControllerListView(APIView):

    def get(self, request):
        spare_parts = SpareParts.objects.all()[:1000]
        return render(request, 'spare_parts/spare_parts_list.html', {'spare_parts': spare_parts})

class PartControllerListApiView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    part_controller_serializer = PartControllerSerializer
    container_serializer = NewSkuContainerSerializer
    special_container_serializer = SpecialSpareContainerSerializer

    def get(self, request, *args, **kwargs):

        exclude_status = ['Closed', 'Completed']

        global_search = request.GET.get('global_search')
        # Filtering logic
        if not global_search:
            container_result = SpareContainer.objects.all().exclude(status__in=exclude_status)
            spare_container_list = SpecialSpareContainer.objects.all().exclude(status__in=exclude_status)
        else:
            container_result = SpareContainer.objects.filter(
                Q(container_name__icontains=global_search) |
                Q(status__icontains=global_search) |
                Q(id__icontains=global_search) |
                Q(created_user__username__icontains=global_search) |
                Q(comments__icontains=global_search) |
                Q(location__icontains=global_search) |
                Q(date_updated__icontains=global_search) |
                Q(date_created__icontains=global_search) |
                Q(date_resolved__icontains=global_search) |
                Q(date_closed__icontains=global_search) |
                Q(part_number__icontains=global_search) |
                Q(last_updated_by__username__icontains=global_search)
            ).exclude(status__in=exclude_status)

            spare_container_list = SpecialSpareContainer.objects.filter(
                Q(container_name__icontains=global_search) |
                Q(status__icontains=global_search) |
                Q(scid__icontains=global_search) |
                Q(created_user__username__icontains=global_search) |
                Q(comments__icontains=global_search) |
                Q(location__icontains=global_search) |
                Q(date_updated__icontains=global_search) |
                Q(date_created__icontains=global_search) |
                Q(date_resolved__icontains=global_search) |
                Q(date_closed__icontains=global_search) |
                Q(part_number__icontains=global_search) |
                Q(last_updated_by__username__icontains=global_search)
            ).exclude(status__in=exclude_status)
        parts_list = []

        per_page = request.GET.get('per_page', 25)
        sort = request.GET.get('sort')
        table_column = request.GET.get('table_column')

        paginator = PageNumberPagination()
        paginator.page_size = int(per_page)

        if container_result or spare_container_list:
            parts_result = self.container_serializer(instance=container_result, many=True)
            spare_containers = self.special_container_serializer(instance=spare_container_list, many=True)
            result = parts_result.data + spare_containers.data
            if sort and table_column:
                try:
                    if sort == "asc":
                        if table_column in ["last_updated_by", "container_name", "sku_list", "template_sku",
                                            "created_user", "location", "comments"]:
                            if table_column == "sku_list":
                                result = [dict(res) for res in result]
                                result.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower().strip()))
                            else:
                                result.sort(key=lambda x: (x[table_column] is not None, str(x[table_column]).lower()))
                        elif table_column in ["rma"]:
                            parts_result = self.container_serializer(instance=container_result.order_by("rma"), many=True)
                            spare_containers = self.special_container_serializer(
                                instance=spare_container_list.order_by("rma"), many=True)

                            result = json.loads(json.dumps(parts_result.data)) + json.loads(
                                json.dumps(spare_containers.data))
                            result.sort(key=lambda x: (x[table_column] is not None, x[table_column]))
                        else:
                            result = sorted(result, key=itemgetter(table_column))
                    elif sort == "desc":
                        if table_column in ["last_updated_by", "container_name", "sku_list", "template_sku",
                                            "created_user", "location", "comments"]:
                            if table_column == "sku_list":
                                result = [dict(res) for res in result]
                                result.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower().strip()),
                                    reverse=True)
                            else:
                                result.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower()),
                                    reverse=True)
                        elif table_column in ["rma"]:
                            parts_result = self.container_serializer(instance=container_result.order_by("-rma"), many=True)
                            spare_containers = self.special_container_serializer(
                                instance=spare_container_list.order_by("-rma"), many=True)

                            result = json.loads(json.dumps(parts_result.data)) + json.loads(
                                json.dumps(spare_containers.data))
                            result.sort(key=lambda x: (x[table_column] is not None, x[table_column]),
                                        reverse=True)
                        else:
                            result = sorted(result, key=itemgetter(table_column), reverse=True)
                except:
                    pass

            result_page = paginator.paginate_queryset(result, request)

        # print(f"Result Check {result}")

        if result:
            return Response({
                'status': True,
                'message': "Data Fetched Successfully",
                'data': {
                    'parts_list': result_page,
                    'total_records': len(container_result) + len(spare_container_list),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    'sku_type': 'sku_container',
                    "next": paginator.get_next_link(),
                    "previous": paginator.get_previous_link(),
                }
            }, status=status.HTTP_200_OK)
        
        return Response({
            'status': False,
            'message': "No Data Available",
            'data': []
        }, status=status.HTTP_404_NOT_FOUND)


def container_form(request):
    if request.method == 'POST':
        form = ContainerForm(request.POST)
        if form.is_valid():
            container = form.save(commit=False)
            container.created_user = request.user
            container.date_created = timezone.now()
            container.save()
            return redirect('spare_parts_list')
    else:
        form = ContainerForm()
    return render(request, 'spare_parts/container_form.html', {'form': form})


class CreateSpareContainerAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spare_template_serializer = SpareTemplatesSerializer

    def get(self, request):
        sku_obj = SpareTemplates.objects.all().order_by('-id')

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page', 25)
        paginator.page_size = int(per_page)
        part_result_page = paginator.paginate_queryset(sku_obj, request)

        if SparePartSettings.objects.first():
            spare_status = SparePartSettings.objects.first().status.split(",")
            warehouse = SparePartSettings.objects.first().warehouse.split(",")
        else:
            spare_status = []
            warehouse = []

        if sku_obj:
            part_list = self.spare_template_serializer(instance=part_result_page, many=True)

            response = {
                'status': True,
                'data': {
                    'template_list': part_list.data,
                    'total_records': sku_obj.count(),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    'next': paginator.get_next_link(),
                    'previous': paginator.get_previous_link(),
                    'spare_status': spare_status,
                    'warehouse' : warehouse,
                },
                'message': "Data Fetch Successfully"
            }
        else:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)

        return Response(response, status=status.HTTP_200_OK)

    def post(self, request):
        try:
            data = request.data
            print('requset date', data)
            name = data.get("container_name")
            container_status = data.get("status")
            warehouse = data.get("warehouse")
            template_id = data.get("template_id") or data.get("part")
            parts = data.get("parts")
            comments = data.get("comments")
            comment = ""
            if comments and isinstance(comments, str):
                if comments.startswith('<p>') and comments.endswith('</p>'):
                    comment = comments[3:-4]
                else:
                    comment = comments
            location = data.get("location")
            container = data.get("container")
            rma_id = data.get("rma_id")
            part_number = data.get("part_number")
            date = timezone.now()

            # Container Created
            if rma_id:
                rma = NewRma.objects.filter(rma_id=rma_id).first()
            else:
                rma = None
            print(f"rma_id - {rma_id}\n RMA - {rma}")

           # Validate template_id exists before creating container
            if not template_id:
                return Response({
                    'success': 0,
                    'message': 'Part ID is required.',
                    'status': False
                }, status=status.HTTP_400_BAD_REQUEST)
            
            template_obj = SpareParts.objects.filter(id=template_id).first()
            if not template_obj:
                return Response({
                    'success': 0,
                    'message': f'Part ({template_id}) does not exist.',
                    'status': False
                }, status=status.HTTP_400_BAD_REQUEST)

            sku_status = SpareContainer.objects.create(
                container_name=name,
                date_created=date,
                created_user=request.user,
                status=container_status,
                warehouse = warehouse,
                part_id=template_obj.id,
                comments=comment,
                location=location,
                rma=rma,
                part_number=part_number,
                last_updated_by=request.user
            )

            SparePartsTracker.objects.create(
                sku_type="Container",
                activity="Created",
                time=date,
                user=request.user
            )
            # PENDING AND PENDING WITH ISSUE TRACKER --- T1
            # PORPI - Pending OR Pending with Issues
            if container_status == "Pending" or container_status == "Pending with Issues":
                SparePartsTracker.objects.create(
                    sku_type="PORPI",
                    activity=container_status,
                    time=datetime.now(),
                    user=request.user
                )

            # SpareContainerComments.objects.create(
            #     container=sku_status,
            #     comments=data.get("comments"),
            #     date_created=datetime.now(),
            #     created_user=request.user
            # )

            # print(f"SKU Status - {sku_status.id}")
            # Logs(
            #     log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | Action - Container Created '
            #         '| Date time - %s' % (
            #             sku_status.id,
            #             request.user,
            #             datetime.now(tz=tz).strftime(
            #                 '%I:%M:%S %p - %d %B %Y')),
            #     event={
            #         "Container ID": sku_status.id,
            #         "Container Name": name,
            #         "Container Status": container_status,
            #         "Part ID": template_id,
            #         "Comments": comments,
            #         "Location": location,
            #         "RMA ID": rma.id if rma else None,

            #     } ,item_id=f"CID_{sku_status.id}"
            # ).save()

            # Updating Quantity and requested quantity.
             # print(f"Parts - {parts}")
            # quantity_requested = []
            # for part in parts:
            #     quantity_requested.append(f'{part["part_name"]} || {part["quantity_requested"]}')

            # print(quantity_requested)

            for item in parts:
                # print(f"item ID - {item['id']}")
                part_id = SpareParts.objects.get(id=item['id'])
                qty_req = item.get("quantity_requested")
                template_obj = SpareParts.objects.get(id=template_id)

                test = SpareContainerParts.objects.create(
                    part=part_id,
                    quantity=item.get("quantity"),
                    container=sku_status,
                    template=template_obj,
                    quantity_requested=item.get("quantity_requested")
                )

                #   UPDATING STOCK, QUANTITY AND QUANTITY REQUESTED
                # When the part is added to a container, the actual qty should get reduced to the requested qty
                if part_id and qty_req:
                    #  UPDATING STOCK VALUE FOR THE SPARE PARTS
                    scp_list = SpareContainerParts.objects.filter(part__part_name=part_id.part_name)
                    total = 0
                    for scp in scp_list:
                        total = total + scp.quantity_requested
                    part_id.requested_quantity = total
                    # print(f"TOTAL - {total}, qty - {part_id.quantity}")
                    if int(total) < int(part_id.quantity) or int(total) == int(part_id.quantity):
                        part_id.stock = "In Stock"
                    else:
                        part_id.stock = "Need Stock"

                    part_id.save()

            return Response({
                'success': 1,
                'container_id': sku_status.id,
                'message': 'Container Created Successfully',
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })


# Spare part container edit view
class SkuContainerEditView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spare_container_edit_serializer = SpareContainerEditSerializer

    def get(self, request, id):
        try:
            print("test 1")
            skucontainer_results = SpareContainer.objects.filter(id=id).first()
            if not skucontainer_results:
                return Response({
                    'status': False,
                    'data': [],
                    'message': f"SpareContainer {id} not found."
                }, status=status.HTTP_404_NOT_FOUND)

            print(skucontainer_results.created_user.username)
            user_created = skucontainer_results.created_user.username
            user_updated = skucontainer_results.last_updated_by.username
            date_created1 = skucontainer_results.date_created
            date_created = date_created1.strftime('%d %b %Y, %I:%M %p')
            date_updated1 = skucontainer_results.date_updated
            date_updated = date_updated1.strftime('%d %b %Y, %I:%M %p')
            print("skucontainer_results",skucontainer_results)
            selected_part_sku = PartSKU.objects.filter(spare_container=skucontainer_results)
            selected_partsku_serializer = PartSKUSerializer(selected_part_sku, many=True,
                                                            fields=["part_sku_name", "id"])
            comment_serializer = ""
            # print(selected_partsku_serializer.data)
            if skucontainer_results:
                comment_history = SpareContainerComments.objects.filter(container=skucontainer_results).order_by(
                    '-date_created')
                comment_serializer = ContainerCommentHistory(comment_history, many=True)
            parts_list = []
            # < Spare container edit image/video upload modifications || SR || VUEJ-1255>
            sparepartVideos = SparePartFiles.objects.filter(sparecontainer_id=id).filter(Q(images__icontains='.mp4') |
                                                                             Q(images__icontains='.mov') |
                                                                             Q(images__icontains='.avi'))
            sparepartImages = SparePartFiles.objects.filter(sparecontainer_id=id).filter(Q(images__icontains='.jpg') |
                                                                             Q(images__icontains='.jpeg') |
                                                                             Q(images__icontains='.png'))

            SparepartVideoSerializers = SparePartsFileSerializer(sparepartVideos,many=True)
            sparepartImagesSerializers = SparePartsFileSerializer(sparepartImages,many=True)
            print("TEST 4")
            sku_sku_parts = SpareParts.objects.filter(spare_type="SKU_PART")
            if sku_sku_parts:
                for value in sku_sku_parts:
                    part_dict = {
                        'id': value.id,
                        'part_name': value.part_name
                    }
                    parts_list.append(part_dict)
            if SparePartSettings.objects.first():
                spare_status = SparePartSettings.objects.first().status.split(",")
                spare_warehouse = SparePartSettings.objects.first().warehouse.split(",")
                part_sku_list = PartSKU.objects.filter(spare_container=None,
                                                       special_container=None,
                                                       part_sku_status="Available")
                partsku_serializer = PartSKUSerializer(part_sku_list, many=True, fields=["part_sku_name", "id"])

            else:
                spare_status = []
                spare_warehouse = []

            super_user = False

            superusers = User.objects.filter(is_superuser=True)

            for user in superusers:
                if user.username == request.user.username:
                    super_user = True

            if skucontainer_results:
                parts_result = self.spare_container_edit_serializer(
                    instance=skucontainer_results,  context={'request': request}
                )
                print(f"parts result {parts_result}")
                response = {
                    'status': True,
                    'all_parts': parts_list,
                    'super_user':super_user,
                    'comments': comment_serializer.data if comment_serializer else None,
                    'data': {
                        'user_created': user_created,
                        'user_updated': user_updated,
                        'date_created': date_created,
                        'date_updated': date_updated,
                        'parts_list': parts_result.data,
                        'spare_status': spare_status,
                        'spare_warehouse': spare_warehouse,
                        'part_sku_list': partsku_serializer.data,
                        'selected_partsku_list': selected_partsku_serializer.data,
                        # < Spare container edit image/video upload modifications || SR || VUEJ-1255>
                        'videos':SparepartVideoSerializers.data if SparepartVideoSerializers else [],
                        'images':sparepartImagesSerializers.data if sparepartImagesSerializers else [],
                    },
                    'message': "Data Fetched Successfully"
                }
                return Response(response, status=status.HTTP_200_OK)
        # except SpareContainer.DoesNotExist:
        #     response = {
        #         'status': False,
        #         'data': [],
        #         'message': "No Data Availab-le"
        #     }
        #     return Response(response, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            print(e)
            response = {
                    'status': False,
                    'data': [],
                    'message': e
                }
            return Response(response, status=status.HTTP_404_NOT_FOUND)

    def post(self, request, id):
        try:
            # print(f"lll {request.data}")
            data = request.data
            container_name = data.get("container_name")
            sku_container = SpareContainer.objects.get(id=id)
            partsku = data.get("partsku")
            print(f"CCCC - {container_name}")
            # < Spare container edit image/video upload modifications || SR || VUEJ-1255>
            try:
                if request.FILES:
                    sparecontainer_files = request.FILES.getlist('sparepartfiles')
                else:
                    sparecontainer_files = []
            except Exception as e:
                print(e)
                sparecontainer_files = []

            # Check for keys (strings) in data
            sparecontainer_keys = data.getlist('sparepartfiles', []) if hasattr(data, 'getlist') else data.get('sparepartfiles', [])
            if isinstance(sparecontainer_keys, str):
                sparecontainer_keys = [sparecontainer_keys]
            if sparecontainer_files:
                for file in sparecontainer_files:
                    if file:
                        image_key, _ = generate_s3_image_key(file, sku_container.id, prefix="sparecontainer-files", generate_thumb=True)
                        img = SparePartFiles(
                            sparecontainer_id=sku_container,
                        )
                        img.images.name = image_key # Store S3 key
                        img.save()
                        print(img.images.name)

            # Handle S3 Keys (Frontend Upload)
            if sparecontainer_keys:
                 for key in sparecontainer_keys:
                     if isinstance(key, str) and key:
                        image_key = normalize_image_key(key)
                        spareparts_file = SparePartFiles.objects.filter(images=image_key).first()

                        if spareparts_file:
                            continue

                        if image_key:
                            img = SparePartFiles(
                                sparecontainer_id=sku_container,
                            )
                            img.images.name = image_key # Store S3 key
                            img.save()

            if not container_name:
                response = {
                    'success': 0,
                    'message': "Enter a valid container name"
                }
                return Response(response, status=status.HTTP_404_NOT_FOUND)
            if partsku:
                partsku_ids = [int(part["value"]) for part in partsku]
                updated_partsku = PartSKU.objects.filter(id__in=partsku_ids)
                part_id_list, part_sku_name_list = [], []
                for part in updated_partsku:
                    if part.spare_container is None:
                        part_id_list.append(str(part.id))
                        part_sku_name_list.append(part.part_sku_name)
                        part.spare_container = sku_container
                        part.part_sku_status = "In Use"
                        part.save()
                left_partsku = PartSKU.objects.filter(spare_container=sku_container
                                                      ).exclude(id__in=[sku.id for sku in updated_partsku])
                left_part_id_list, left_part_skuname_list = [], []
                for left in left_partsku:
                    left_part_id_list.append(str(left.id))
                    left_part_skuname_list.append(left.part_sku_name)
                    left.spare_container = None
                    left.part_sku_status = "Available"
                    left.save()

                SparePartsTracker.objects.create(
                    sku_type="PartSKU",
                    activity="Updated",
                    time=datetime.now(),
                    user=request.user
                )
                if left_part_id_list:
                    Logs(
                        log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                            'Action - PartSKU Removed with IDs - [%s] | Date time - %s' % (
                                sku_container.id,
                                request.user,
                                ', '.join(left_part_id_list),
                                datetime.now(tz=tz).strftime(
                                    '%I:%M:%S %p - %d %B %Y')),
                        event={
                            "Container ID": sku_container.id,
                            "Container Name": data.get('container_name'),
                            "PartSKU IDs": left_part_id_list,
                            "PartSKU Name": left_part_skuname_list
                        },item_id=f"CID_{sku_container.id}"
                    ).save()
                if part_id_list:
                    Logs(
                        log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                            'Action - PartSKU Added with IDs - [%s] | Date time - %s' % (
                                sku_container.id,
                                request.user,
                                ', '.join(part_id_list),
                                datetime.now(tz=tz).strftime(
                                    '%I:%M:%S %p - %d %B %Y')),
                        event={
                            "Container ID": sku_container.id,
                            "Container Name": data.get('container_name'),
                            "PartSKU IDs": part_id_list,
                            "PartSKU Name": part_sku_name_list
                        },item_id=f"CID_{sku_container.id}"
                    ).save()
            else:
                part_sku_list = PartSKU.objects.filter(spare_container=sku_container)
                if part_sku_list:
                    Logs(
                        log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                            'Action - PartSKU Removed with IDs - [%s] | Date time - %s' % (
                                sku_container.id,
                                request.user,
                                ', '.join([str(part.id) for part in part_sku_list]),
                                datetime.now(tz=tz).strftime(
                                    '%I:%M:%S %p - %d %B %Y')),
                        event={
                            "Container ID": sku_container.id,
                            "Container Name": data.get('container_name'),
                            "PartSKU IDs": ', '.join([str(part.id) for part in part_sku_list]),
                            "PartSKU Name": [sku.part_sku_name for sku in part_sku_list]
                        },item_id=f"CID_{sku_container.id}"
                    ).save()
                    part_sku_list.update(spare_container=None, part_sku_status="Available")
            sku_container.container_name = data.get('container_name')
            comments = data.get('comments')
            if comments and isinstance(comments, str):
                if comments.startswith('<p>') and comments.endswith('</p>'):
                    sku_container.comments = comments[3:-4]
                else:
                    sku_container.comments = comments
            else:
                sku_container.comments = comments
            sku_container.part_number = data.get('part_number')
            sku_container.location = data.get('location')
            sku_container.warehouse = data.get('warehouse')
            status_flag = sku_container.status
            if sku_container.status != data.get('status'):
                statustime = ContainerStatusTimeTracking.objects.\
                    filter(spare_container=sku_container).order_by('-id').first()
                if statustime:
                    in_time = ((timezone.now() - statustime.time).total_seconds() / 3600) / 24
                    ContainerStatusTimeTracking.objects.create(spare_container=sku_container,
                                               in_status_time=in_time,spare_part_status=status_flag)
                else:
                    in_time = ((timezone.now() - sku_container.date_updated).total_seconds() / 3600) / 24
                    ContainerStatusTimeTracking.objects.create(spare_container=sku_container,
                                                               in_status_time=in_time,
                                                               spare_part_status=status_flag)
            sku_container.status = data.get('status')

            container_status = data.get('status')
            # PENDING AND PENDING WITH ISSUE TRACKER --- T1
            # PORPI - Pending OR Pending with Issues
            if container_status == "Pending" or container_status == "Pending with Issues":
                if status_flag != "Pending" and status_flag != "Pending with Issues":
                    SparePartsTracker.objects.create(
                        sku_type="PORPI",
                        activity=container_status,
                        time=datetime.now(),
                        user=request.user
                    )
            # END --- T1
            if container_status == "Closed":
                sku_container.date_closed = timezone.now()
            sku_container.quantity_requested = data.get("quantity_requested")
            if not sku_container.quantity_requested:
                sku_container.quantity_requested = None
            sku_container.date_updated = datetime.now()
            sku_container.last_updated_by = request.user
            sku_container.save()
            part_id = getattr(sku_container, "part_id", None)
            if part_id:
                spare_part = SpareParts.objects.filter(id=part_id).first()
                if spare_part:
                    qty = data.get('quantity')
                    # normalize empty string -> None
                    spare_part.quantity = None if qty in (None, '') else qty
                    spare_part.save()
                else:
                    logger.debug(f"SpareParts with id {part_id} not found for container {sku_container.id}")
            else:
                logger.debug(f"SpareContainer {sku_container.id} has no part_id set")
            SparePartsTracker.objects.create(
                sku_type="Container",
                activity="Updated",
                time=datetime.now(),
                user=request.user
            )
            Logs(
                log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                    'Action - Container Edited | Date time - %s' % (
                        sku_container.id,
                        request.user,
                        datetime.now(tz=tz).strftime(
                            '%I:%M:%S %p - %d %B %Y')),
                event={
                    "Container ID": sku_container.id,
                    "Container Name": data.get('container_name'),
                    "Comments": data.get('comments'),
                    "Part Number": data.get('part_number'),
                    "Container Status": data.get('status'),
                    "Location": data.get('location'),
                    "Comments": data.get('comments')

                },item_id=f"CID_{sku_container.id}"
            ).save()
        except SpareContainer.DoesNotExist:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            response = {
                'status': False,
                'message': str(e)
            }
            return Response(response, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            'success': 1,
            'message': 'Data Updated Successfully',
        }, status=status.HTTP_200_OK)


class SpareContainerEditApiView(APIView):
    # todo add part sku code here
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        try:
            print("get worked correctly")
            id = request.GET.get("id")

            spare_container = SpecialSpareContainer.objects.filter(id=id).first()
            selected_part_sku = PartSKU.objects.filter(special_container=spare_container)
            selected_partsku_serializer = PartSKUSerializer(selected_part_sku, many=True,
                                                            fields=["part_sku_name", "id"])
            print("reached here after partsku")
            spare_serializer = SpecialSpareContainerEditSerializer(instance=spare_container)
            spare_comments = SpecialSpareContainerComments.objects.filter(container=spare_container).order_by(
                '-date_created')
            comment_serializer = SpareContainerCommentHistory(instance=spare_comments, many=True)

            if SparePartSettings.objects.first():
                spare_status = SparePartSettings.objects.first().status.split(",")
                spare_warehouse = SparePartSettings.objects.first().warehouse.split(",")
                part_sku_list = PartSKU.objects.filter(spare_container=None,
                                                       special_container=None,
                                                       part_sku_status="Available")
                partsku_serializer = PartSKUSerializer(part_sku_list, many=True, fields=["part_sku_name", "id"])

            else:
                spare_status = []
                spare_warehouse = []

            spareVideos = SpareContainerFiles.objects.filter(sparecontainer_id=spare_container).filter(Q(images__icontains='.mp4') |
                                                                                         Q(images__icontains='.mov') |
                                                                                         Q(images__icontains='.avi'))

            spareImages = SpareContainerFiles.objects.filter(sparecontainer_id=spare_container).filter(Q(images__icontains='.jpg') |
                                                                                         Q(images__icontains='.jpeg') |
                                                                                         Q(images__icontains='.png'))
            # print("spare IMages", spareImages)

            SparepartVideoSerializers = SpareContainerFileSerializer(spareVideos, many=True)
            sparepartImagesSerializers = SpareContainerFileSerializer(spareImages, many=True)


            print(f"id = {id}")
            return Response({
                'success': 1,
                'data': spare_serializer.data,
                'spare_status': spare_status,
                'spare_warehouse': spare_warehouse,
                'special_comment_history': comment_serializer.data,
                'part_sku_list': partsku_serializer.data,
                'selected_partsku_list': selected_partsku_serializer.data,
                'images' : sparepartImagesSerializers.data,
                'videos': SparepartVideoSerializers.data,

            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })

    def post(self, request):
        try:
            data = request.data
            # print(data.get("part"))
            spare_container = SpecialSpareContainer.objects.filter(id=data.get('id')).first()
            status_flag = spare_container.status
            spare_container.container_name = data.get("container_name")
            spare_container.part_number = data.get("part_number")
            status_flag = spare_container.status
            sparecontainerfiles = []
            try:
                if request.FILES:
                    sparecontainerfiles = request.FILES.getlist("sparecontainerfiles")
            except:
                pass
            
            # Check for keys (strings) in data
            sparecontainer_keys = data.getlist('sparecontainerfiles', []) if hasattr(data, 'getlist') else data.get('sparecontainerfiles', [])
            if isinstance(sparecontainer_keys, str):
                sparecontainer_keys = [sparecontainer_keys]

            if sparecontainerfiles:
                for file in sparecontainerfiles:
                    if file:
                        image_key, _ = generate_s3_image_key(file, spare_container.id, prefix="special-sparecontainer-files", generate_thumb=True)
                        img = SpareContainerFiles(
                            sparecontainer_id=spare_container,
                        )
                        img.images.name = image_key
                        img.save()
                        print("IMAGE SAVED",img.images.name)
            
            # Handle S3 Keys
            if sparecontainer_keys:
                for key in sparecontainer_keys:
                    if isinstance(key, str) and key:
                        image_key = normalize_image_key(key)
                        if image_key:
                            img = SpareContainerFiles(
                                sparecontainer_id=spare_container,
                            )
                            img.images.name = image_key
                            img.save()
                    print("IMAGE SAVED",img.images.name)
            if spare_container.status != data.get('status'):
                statustime = ContainerStatusTimeTracking.objects.\
                    filter(special_container=spare_container).order_by('-id').first()
                if statustime:
                    in_time = ((datetime.now() - statustime.time).total_seconds() / 3600) / 24
                    ContainerStatusTimeTracking.objects.create(special_container=spare_container,
                                               in_status_time=in_time,spare_part_status=status_flag)
                else:
                    in_time = ((datetime.now() - spare_container.date_updated).total_seconds() / 3600) / 24
                    ContainerStatusTimeTracking.objects.create(special_container=spare_container,
                                                               in_status_time=in_time,
                                                               spare_part_status=status_flag)
            spare_container.status = data.get("status")
            spare_container.location = data.get("location")
            spare_container.warehouse = data.get("warehouse")
            comments = data.get("comments")
            if comments and isinstance(comments, str):
                if comments.startswith('<p>') and comments.endswith('</p>'):
                    spare_container.comments = comments[3:-4]
                else:
                    spare_container.comments = comments
            else:
                spare_container.comments = comments
            spare_container.part = data.get("template_id") or data.get("part")
            partsku = data.get("partsku")
            spare_container.date_updated = datetime.now()
            spare_container.last_updated_by = request.user
            if data.get("status") == 'Completed':
                spare_container.date_resolved = timezone.now()
            if data.get("status") == 'Closed':
                spare_container.date_closed = timezone.now()
            spare_container.save()
            # PENDING AND PENDING WITH ISSUE TRACKER --- T1
            # PORPI - Pending OR Pending with Issues
            if data.get("status") == "Pending" or data.get("status") == "Pending with Issues":
                if status_flag != "Pending" and status_flag != "Pending with Issues":
                    SparePartsTracker.objects.create(
                        sku_type="PORPI",
                        activity=data.get("status"),
                        time=datetime.now(),
                        user=request.user
                    )
            # ------------------------------------------------------------------------
            if partsku:
                # print("inside if part sku")
                partsku_ids = [int(part["value"]) for part in partsku]
                updated_partsku = PartSKU.objects.filter(id__in=partsku_ids)
                part_id_list, part_sku_name_list = [], []
                for part in updated_partsku:
                    if part.special_container is None:
                        part_id_list.append(str(part.id))
                        part_sku_name_list.append(part.part_sku_name)
                        part.special_container = spare_container
                        part.part_sku_status = "In Use"
                        part.save()
                left_partsku = PartSKU.objects.filter(special_container=spare_container
                                                      ).exclude(id__in=[sku.id for sku in updated_partsku])
                left_part_id_list, left_part_skuname_list = [], []
                for left in left_partsku:
                    left_part_id_list.append(str(left.id))
                    left_part_skuname_list.append(left.part_sku_name)
                    left.special_container = None
                    left.part_sku_status = "Available"
                    left.save()
                if left_part_id_list:
                    Logs(
                        log='| Spare_Parts_Container_Controller_Spare_Container_ID_PO%s | User - %s | '
                            'Action - PartSKU Removed with IDs - [%s] | Date time - %s' % (
                                spare_container.id,
                                request.user,
                                ', '.join(left_part_id_list),
                                datetime.now(tz=tz).strftime(
                                    '%I:%M:%S %p - %d %B %Y')),
                        event={
                            "Container ID": spare_container.id,
                            "Container Name": data.get('container_name'),
                            "PartSKU IDs": left_part_id_list,
                            "PartSKU Name": left_part_skuname_list
                        },item_id=f"POCID_PO{spare_container.id}"
                    ).save()
                if part_id_list:
                    Logs(
                        log='| Spare_Parts_Container_Controller_Spare_Container_ID_PO%s | User - %s | '
                            'Action - PartSKU Added with IDs - [%s] | Date time - %s' % (
                                spare_container.id,
                                request.user,
                                ', '.join(part_id_list),
                                datetime.now(tz=tz).strftime(
                                    '%I:%M:%S %p - %d %B %Y')),
                        event={
                            "Container ID": spare_container.id,
                            "Container Name": data.get('container_name'),
                            "PartSKU IDs": part_id_list,
                            "PartSKU Name": part_sku_name_list
                        },item_id=f"POCID_PO{spare_container.id}"
                    ).save()
            else:
                part_sku_list = PartSKU.objects.filter(special_container=spare_container)
                if part_sku_list:
                    Logs(
                        log='| Spare_Parts_Container_Controller_Spare_Container_ID_PO%s | User - %s | '
                            'Action - PartSKU Removed with IDs - [%s] | Date time - %s' % (
                                spare_container.id,
                                request.user,
                                ', '.join([str(part.id) for part in part_sku_list]),
                                datetime.now(tz=tz).strftime(
                                    '%I:%M:%S %p - %d %B %Y')),
                        event={
                            "Container ID": spare_container.id,
                            "Container Name": data.get('container_name'),
                            "PartSKU IDs": ', '.join([str(part.id) for part in part_sku_list]),
                            "PartSKU Name": [sku.part_sku_name for sku in part_sku_list]
                        },item_id=f"POCID_PO{spare_container.id}"
                    ).save()
                    part_sku_list.update(special_container=None, part_sku_status="Available")
            # ----------------------------------------------------------------------------
            SparePartsTracker.objects.create(
                sku_type="Container",
                activity="Updated",
                time=datetime.now(),
                user=request.user
            )
            # END --- T1
            Logs(
                log='| Spare_Parts_Container_Controller_Spare_Container_ID_PO%s | User - %s | Action - Spare Container Edited '
                    '| Date time - %s' % (
                        spare_container.id,
                        request.user,
                        datetime.now(tz=tz).strftime(
                            '%I:%M:%S %p - %d %B %Y')),
                event={
                    "Container ID": spare_container.id,
                    "Container Name": data.get("container_name"),
                    "Container Status": data.get("status"),
                    "Parts": data.get("template_id") or data.get("part"),
                    "Comments": data.get("comments"),
                    "Location": data.get("location"),
                },item_id=f"POCID_PO{spare_container.id}"
            ).save()
            return Response({
                'data': {
                    'data': data,
                    'message': "Updated successfully",
                    'status': True
                }
            })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })


# NEW FUNCTION FOR CUSTOM FILTER SKU PARTS PAGE
class NewPartControllerFilterView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    sku_part_serializer = PartControllerFilterSerializer
    container_serializer = NewSkuContainerSerializer
    special_container_serializer = SpecialSpareContainerSerializer
    parts_serializer = NewSkuPartsSerializer

    def post(self, request):
        try:
            data = request.POST
            per_page = request.GET.get('per_page', 25)
            sku_type = data.get('sku_type') if data.get('sku_type') else "sku_container"
            sku = data.get('sku')
            rma = data.get('rma')
            warehouse = data.get('warehouse')
            part_name = data.get('part_name')
            sku_container_id = data.get('container_id')
            stock_status = data.get('stock_status')
            sku_status = data.getlist('status')
            template_sku = data.get('templatesku')
            template_name = data.get('template_name')
            sort_column = data.get('sort_column')
            sort_order = data.get('sort_order')
            container_name = data.get('container_name')
            comments = data.get('comments')
            location = data.get('location')
            last_updated_by = data.get('last_updated_by')
            created_by = data.get('created_by')

            last_updated_date_start = data.get('last_updated_date_start')
            last_updated_date_end = data.get('last_updated_date_end')

            created_date_start = data.get('created_date_start')
            created_date_end = data.get('created_date_end')
            sort = data.get('sort')
            table_column = data.get('table_column')

            paginator = PageNumberPagination()
            container_list = []
            part_list = []
            spare_container_list = []

            if last_updated_date_start:
                last_updated_date_start = datetime.strptime(last_updated_date_start, '%d-%m-%Y').strftime('%Y-%m-%d')
            if last_updated_date_end:
                last_updated_date_end = datetime.strptime(last_updated_date_end, '%d-%m-%Y').strftime('%Y-%m-%d')

            if created_date_start:
                created_date_start = datetime.strptime(created_date_start, '%d-%m-%Y').strftime('%Y-%m-%d')
            if created_date_end:
                created_date_end = datetime.strptime(created_date_end, '%d-%m-%Y').strftime('%Y-%m-%d')

            if sku_type == "sku_container":
                container_list = SpareContainer.objects.all()

                if sku:
                    container_list = container_list.filter(part__parts__sku__icontains=sku.strip())

                if comments:
                    for containers in container_list:
                        test = containers.get_comment(comments)
                        if test == False:
                            container_list = container_list.exclude(id=containers.id)
                if part_name:
                    container_list = container_list.filter(part__parts__part_name__icontains=part_name.strip())
                if container_name:
                    container_list = container_list.filter(container_name__icontains=container_name.strip())
                if stock_status:
                    for containers in container_list:
                        if part_name:
                            parts = SpareParts.objects.filter(part_name__icontains=part_name.strip())
                        elif sku:
                            parts = SpareParts.objects.filter(sku=sku)
                        else:
                            parts = containers.part.parts.all()
                        need_stock_flag = False
                        in_stock_flag = False
                        both_flag = True
                        for part in parts:
                            scp = SpareContainerParts.objects.filter(part=part).filter(container=containers).first()
                            if scp:
                                if scp.quantity >= 1 and scp.quantity_requested <= 0:
                                    # in_stock_flag = True
                                    if stock_status == "Need Stock":
                                        container_list = container_list.exclude(id=containers.id)
                                if scp.quantity_requested >= 1 and scp.quantity <= 0:
                                    # need_stock_flag = True
                                    if stock_status == "In Stock":
                                        container_list = container_list.exclude(id=containers.id)
                                if scp.quantity_requested >= 1 and scp.quantity >= 1:
                                    # in_stock_flag = True
                                    # need_stock_flag = True
                                    pass
                                if scp.quantity_requested <= 0 and scp.quantity <= 0:
                                    # both_flag = False
                                    container_list = container_list.exclude(id=containers.id)
                        logger.debug(
                            f"Container ID - {containers.id} | In stock flag - {in_stock_flag} | Need stock flag - {need_stock_flag} | Both Flag - {both_flag}")
                        # if not both_flag:
                        #     container_list = container_list.exclude(id=containers.id)
                        # if stock_status == "In Stock" and need_stock_flag:
                        #     container_list = container_list.exclude(id=containers.id)
                        # if stock_status == "Need Stock" and in_stock_flag:
                        #     container_list = container_list.exclude(id=containers.id)
                exclude_status = ['Closed', 'Completed']
                if len(sku_status) > 0:
                    container_list = container_list.filter(status__in=sku_status)
                else:
                    container_list = container_list.exclude(status__in=exclude_status)

                if last_updated_date_start:
                    # print(container_list)
                    # print(last_updated_date_start)
                    container_list = container_list.filter(date_updated__date__gte=last_updated_date_start)
                if last_updated_date_end:
                    # print(container_list)
                    # print(last_updated_date_end)
                    container_list = container_list.filter(date_updated__date__lte=last_updated_date_end)

                if created_date_start:
                    # print(container_list)
                    # print(created_date_start)
                    container_list = container_list.filter(date_created__date__gte=created_date_start)
                if created_date_end:
                    # print(container_list)
                    # print(created_date_end)
                    container_list = container_list.filter(date_created__date__lte=created_date_end)

                if rma:
                    container_list = container_list.filter(rma__rma_id=rma)
                if template_sku:
                    # print("Test")
                    template_id = SpareTemplates.objects.filter(
                        sku__icontains=template_sku.strip()).values_list('template_id')
                    if template_id:
                        container_list = container_list.filter(part__template_id__in=template_id)
                if template_name:
                    template_id = SpareTemplates.objects.filter(
                        template_id=template_name).values_list('template_id')
                    if template_id:
                        container_list = container_list.filter(part__template_id__in=template_id)
                if location:
                    container_list = container_list.filter(location__icontains=location.strip())
                if sku_container_id:
                    if sku_container_id.isdigit():
                        container_list = container_list.filter(id=sku_container_id)
                    else:
                        container_list = []
                # print(f"Conatiner list --\n{container_list}")

                if last_updated_by:
                    container_list = container_list.filter(last_updated_by__username=last_updated_by)
                if created_by:
                    container_list = container_list.filter(created_user__username=created_by)
                if warehouse:
                    container_list = container_list.filter(warehouse=warehouse)

                # Spare container filtering
                spare_container_list = SpecialSpareContainer.objects.all()

                if comments:
                    for spare_containers in spare_container_list:
                        test = spare_containers.get_comment(comments)
                        if test == False:
                            spare_container_list = spare_container_list.exclude(id=spare_containers.id)

                if sku_container_id:
                    # print(sku_container_id)
                    spare_container_list = spare_container_list.filter(scid=(str(sku_container_id)).upper())
                if sku:
                    for spare_containers in spare_container_list:
                        parts = str(spare_containers.part).replace("'", '"')
                        #logger.debug("Here1")
                        parts_list = []
                        if str(parts) != "None":
                            parts_list = json.loads(parts)
                        #logger.debug("Here2 ends")
                        sku_filter = False
                        for part in parts_list:
                            if SpareParts.objects.filter(id=part["id"]).first():
                                if SpareParts.objects.filter(id=part["id"]).first().sku == sku:
                                    sku_filter = True
                        if not sku_filter:
                            spare_container_list = spare_container_list.exclude(id=spare_containers.id)
                if part_name:
                    for spare_containers in spare_container_list:
                        parts = str(spare_containers.part).replace("'", '"')
                        if str(parts) != "None":
                            #logger.debug("Here 3")
                            parts_list = json.loads(parts)
                            #logger.debug("Here3 ends")
                        else:
                            parts_list = []
                        sku_filter = False
                        for part in parts_list:
                            if SpareParts.objects.filter(id=part["id"]).filter(part_name__icontains=part_name.strip()):
                                sku_filter = True
                        if not sku_filter:
                            spare_container_list = spare_container_list.exclude(id=spare_containers.id)
                if container_name:
                    spare_container_list = spare_container_list.filter(container_name__icontains=container_name.strip())
                if location:
                    spare_container_list = spare_container_list.filter(location__icontains=location.strip())
                if rma:
                    spare_container_list = spare_container_list.filter(rma__rma_id=rma)
                if len(sku_status) > 0:
                    spare_container_list = spare_container_list.filter(status__in=sku_status)
                else:
                    spare_container_list = spare_container_list.exclude(status__in=exclude_status)

                if last_updated_date_start:
                    # print(container_list)
                    # print(last_updated_date_start)
                    spare_container_list = spare_container_list.filter(date_updated__date__gte=last_updated_date_start)
                if last_updated_date_end:
                    # print(container_list)
                    # print(last_updated_date_end)
                    spare_container_list = spare_container_list.filter(date_updated__date__lte=last_updated_date_end)

                if created_date_start:
                    # print(container_list)
                    # print(created_date_start)
                    spare_container_list = spare_container_list.filter(date_created__date__gte=created_date_start)
                if created_date_end:
                    # print(container_list)
                    # print(created_date_end)
                    spare_container_list = spare_container_list.filter(date_created__date__lte=created_date_end)

                if template_sku:
                    template_id = SpareTemplates.objects.filter(
                        sku__icontains=template_sku).first()
                    if template_id:
                        spare_container_list = spare_container_list.filter(template=template_id.id)
                if template_name:
                    template_id = SpareTemplates.objects.filter(
                        template_id=template_name).first()
                    if template_id:
                        spare_container_list = spare_container_list.filter(template=template_id.id)
                if last_updated_by:
                    spare_container_list = spare_container_list.filter(last_updated_by__username=last_updated_by)
                if created_by:
                    spare_container_list = spare_container_list.filter(created_user__username=created_by)
                if warehouse:
                    spare_container_list = spare_container_list.filter(warehouse=warehouse)
                if stock_status:
                    for containers in spare_container_list:
                        parts_list = str(containers.part).replace("'", '"')
                        parts = []
                        if parts_list:
                            #logger.debug("Here 6")
                            #logger.debug(parts_list)
                            parts = []
                            if parts_list != "None":
                                parts = json.loads(parts_list)
                            #logger.debug("Here 6 ends")
                        need_stock_flag = False
                        in_stock_flag = False
                        both_flag = True
                        for part in parts:
                            if part:
                                part['quantity'] = 0 if part['quantity'] == "" else part['quantity']
                                part['quantity_requested'] = 0 if part['quantity_requested'] == "" else part['quantity_requested']
                                logger.debug(
                                    f"Parts name - {part['part_name']} || Qty - {int(part['quantity'])} || QTyr - {int(part['quantity_requested'])}")
                                if part_name:
                                    if part['part_name'].strip() == part_name:
                                        if int(part["quantity"]) >= 1 and int(part["quantity_requested"]) <= 0:
                                            in_stock_flag = True
                                        if int(part["quantity_requested"]) >= 1 and int(part["quantity"]) <= 0:
                                            need_stock_flag = True
                                        if int(part["quantity_requested"]) <= 0 and int(part["quantity"]) <= 0:
                                            both_flag = False
                                else:
                                    if int(part["quantity"]) >= 1 and int(part["quantity_requested"]) <= 0:
                                        in_stock_flag = True
                                    if int(part["quantity_requested"]) >= 1 and int(part["quantity"]) <= 0:
                                        need_stock_flag = True
                                    if int(part["quantity_requested"]) <= 0 and int(part["quantity"]) <= 0:
                                        both_flag = False
                        logger.debug(
                            f"Container ID - {containers.id} | In stock flag - {in_stock_flag} | Need stock flag - {need_stock_flag} | Both Flag - {both_flag}")
                        if not both_flag:
                            spare_container_list = spare_container_list.exclude(id=containers.id)
                        if stock_status == "In Stock" and need_stock_flag:
                            spare_container_list = spare_container_list.exclude(id=containers.id)
                        if stock_status == "Need Stock" and in_stock_flag:
                            spare_container_list = spare_container_list.exclude(id=containers.id)
            if sku_type == "sku_part":
                part_list = SpareParts.objects.filter(spare_type="SKU_PART")
                if sku:
                    part_list = part_list.filter(sku__icontains=sku)
                if part_name:
                    part_list = part_list.filter(part_name__icontains=part_name)
                # TODO below
                if stock_status:
                    part_list = part_list.filter(stock=stock_status)
                if sku_status:
                    container_id_s = SpareContainer.objects.filter(status=sku_status).values_list('part_id')
                    part_list = part_list.filter(parts__id__in=container_id_s)

                if last_updated_date_start:
                    part_list = part_list.filter(date_updated__date__gte=last_updated_date_start)

                if last_updated_date_end:
                    part_list = part_list.filter(date_updated__date__lte=last_updated_date_end)

                if created_date_start:
                    part_list = part_list.filter(date_created__date__gte=created_date_start)

                if created_date_end:
                    part_list = part_list.filter(date_created__date__lte=created_date_end)

                if rma:
                    container_id_s = SpareContainer.objects.filter(rma__rma_id=rma).values_list('part_id')
                    part_list = part_list.filter(parts__id__in=container_id_s)
                if last_updated_by:
                    part_list = part_list.filter(last_updated_by__username=last_updated_by)

                if created_by:
                    part_list = part_list.filter(user_created__username=created_by)
            if sku_type == "spare_container":
                pass

            # -------------------
            SkuContainerSerializer = self.container_serializer(instance=container_list, many=True)

            paginator.page_size = 25
            if per_page:
                paginator.page_size = int(per_page)

            if sku_type == "sku_part":

                result_part_page = paginator.paginate_queryset(part_list, request)
                SkuPartSerializer = self.parts_serializer(instance=result_part_page, many=True)
                skuPartSerializer_data = SkuPartSerializer.data
                if sort and table_column:
                    try:
                        if sort == "asc":
                            # print("ascending")
                            if table_column in ["last_updated_by", "sku", "spare_type",
                                                "user_created", "stock"]:
                                skuPartSerializer_data.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower()))
                            elif table_column not in ["date_created", "date_updated"]:
                                # print(f"table_column - {table_column}")
                                skuPartSerializer_data = sorted(skuPartSerializer_data, key=itemgetter(table_column))
                            else:
                                part_list = part_list.order_by(table_column)
                                result_part_page = paginator.paginate_queryset(part_list, request)
                                SkuPartSerializer = self.parts_serializer(instance=result_part_page, many=True)
                                skuPartSerializer_data = SkuPartSerializer.data
                        elif sort == "desc":
                            # print("descending")
                            if table_column in ["last_updated_by", "sku", "spare_type",
                                                "user_created", "stock"]:
                                skuPartSerializer_data.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower()),
                                    reverse=True)
                            elif table_column not in ["date_created", "date_updated"]:
                                # print(f"table_column - {table_column}")
                                skuPartSerializer_data = sorted(skuPartSerializer_data, key=itemgetter(table_column),
                                                                reverse=True)
                            else:
                                part_list = part_list.order_by("-" + table_column)
                                result_part_page = paginator.paginate_queryset(part_list, request)
                                SkuPartSerializer = self.parts_serializer(instance=result_part_page, many=True)
                                skuPartSerializer_data = SkuPartSerializer.data
                    except:
                        pass
            else:
                skuPartSerializer_data = []

            SpecialContainerSerializer = self.special_container_serializer(instance=spare_container_list, many=True)
            container_result = SkuContainerSerializer.data + SpecialContainerSerializer.data

            if sort_column and sort_order:
                try:
                    if sort_order == "Ascending":
                        container_result = sorted(container_result, key=itemgetter(sort_column))
                        skuPartSerializer_data = sorted(skuPartSerializer_data, key=itemgetter(sort_column))
                    elif sort_order == "Descending":
                        container_result = sorted(container_result, key=itemgetter(sort_column), reverse=True)
                        skuPartSerializer_data = sorted(skuPartSerializer_data, key=itemgetter(sort_column),
                                                        reverse=True)
                except:
                    pass

            if sort and table_column:
                try:
                    if sort == "asc":
                        if table_column in ["last_updated_by", "container_name", "sku_list", "template_sku",
                                            "created_user", "location", "comments"]:
                            if table_column == "sku_list":
                                container_result = [dict(container) for container in container_result]
                                container_result.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower().strip()))
                            else:
                                container_result.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower()))
                        elif table_column in ["rma"]:
                            # print("rma asc")
                            SkuContainerSerializer = self.container_serializer(instance=container_list.order_by("rma"),
                                                                               many=True)
                            spare_container_list = spare_container_list.order_by("rma")
                            SpecialContainerSerializer = self.special_container_serializer(instance=spare_container_list,
                                                                                       many=True)
                            container_result = json.loads(json.dumps(SkuContainerSerializer.data)) + json.loads(
                                json.dumps(SpecialContainerSerializer.data))
                            container_result.sort(key=lambda x: (x[table_column] is not None, x[table_column]))
                            # print(container_result)
                        else:
                            container_result = sorted(container_result, key=itemgetter(table_column))
                    elif sort == "desc":
                        if table_column in ["last_updated_by", "container_name", "sku_list", "template_sku",
                                            "created_user", "location", "comments"]:
                            if table_column == "sku_list":
                                container_result = [dict(container) for container in container_result]
                                container_result.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower().strip()),
                                    reverse=True)
                            else:
                                container_result.sort(
                                    key=lambda x: (x[table_column] is not None, str(x[table_column]).lower()),
                                    reverse=True)
                        elif table_column in ["rma"]:
                            SkuContainerSerializer = self.container_serializer(instance=container_list.order_by("-rma"),
                                                                               many=True)
                            spare_container_list = spare_container_list.order_by("-rma")
                            SpecialContainerSerializer = self.special_container_serializer(instance=spare_container_list,
                                                                                       many=True)
                            container_result = json.loads(json.dumps(SkuContainerSerializer.data)) + json.loads(
                                json.dumps(SpecialContainerSerializer.data))
                            container_result.sort(
                                key=lambda x: (x[table_column] is not None, x[table_column]),
                                reverse=True)
                        else:
                            container_result = sorted(container_result, key=itemgetter(table_column), reverse=True)
                except:
                    pass
            if sku_type == "sku_container":
                result_page = paginator.paginate_queryset(container_result, request)
            else:
                result_page = []
            if SparePartSettings.objects.first():
                spare_status = SparePartSettings.objects.first().status.split(",")
            else:
                spare_status = []
            if sku_type == "sku_container":
                total_record = len(container_list) + len(spare_container_list)
            if sku_type == "sku_part":
                total_record = len(part_list)
            response = {
                'status': True,
                'data': {
                    'sku_type': sku_type,
                    'sku_container_list': result_page,
                    'sku_parts_list': skuPartSerializer_data,
                    'spare_container_list': SpecialContainerSerializer.data,
                    'spare_status': spare_status,
                    "total_record": total_record,
                    'page_count': (((str(paginator.page)).split('of')[-1]).replace('>', '')).strip(),
                    "next": paginator.get_next_link(),
                    "previous": paginator.get_previous_link(),
                },
                'message': "Data Fetched Successfully"
            }
            return Response(response, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({
                'status': False,
                'message': str(e)
            })


class UpdateCommentsSpareContainer(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            # print(request.data)
            comment = request.data.get('comment')
            id = request.data.get('container_id')
            if comment and id:
                container = SpareContainer.objects.filter(id=id).first()
                if not container:
                    return Response({
                        'data': {
                        'message': f'Container ({id}) does not exist.',
                        'status': False
                    }}, status=status.HTTP_404_NOT_FOUND)

                container.comments = ""
                container.save()
                SpareContainerComments.objects.create(
                    container=container,
                    comments=comment,
                    date_created=datetime.now(),
                    created_user=request.user
                )
                Logs(
                    log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                        'Action - Container Edited | Date time - %s' % (
                            container.id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Container ID": container.id,
                        "Comments": comment,

                    },item_id=f"CID_{container.id}"
                ).save()

                return Response({
                    'status': True,
                    'message': "Comment Update successfully"
                }, status=status.HTTP_200_OK)
            else:
                return Response({
                    'status': False,
                    'message': "Invalid comment or container id"
                }, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })

class SpareContainerCommentHistorySaveApiView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            data = request.data
            spare_container = SpecialSpareContainer.objects.filter(id=data.get("id")).first()
            if spare_container:
                SpecialSpareContainerComments.objects.create(
                    container=spare_container,
                    comments=data.get("comment"),
                    date_created=datetime.now(),
                    created_user=request.user
                )
                spare_container.comments = ""
                spare_container.date_updated = datetime.now()
                spare_container.last_updated_by = request.user
                spare_container.save()
                Logs(
                    log='| Spare_Parts_Container_Controller_Spare_Container_ID_PO%s | User - %s | Action - Spare Container Edited '
                        '| Date time - %s' % (
                            spare_container.id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Comments": data.get("comment"),
                    },item_id=f"POCID_PO{spare_container.id}"
                ).save()
                return Response({
                    'data': {
                        'data': data,
                        'message': "Updated successfully",
                        'status': True
                    }
                })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })


class SaveCommentHistoryOnEditApiView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            data = request.data
            # print(data)
            spare_flag = data.get("spare_container")
            if spare_flag:
                history = SpecialSpareContainerComments.objects.filter(id=data.get('id')).first()
                history.comments = data.get('comments')
                history.date_updated = datetime.now()
                history.save()
            else:
                history = SpareContainerComments.objects.filter(id=data.get('id')).first()
                history.comments = data.get('comments')
                history.date_updated = datetime.now()
                history.save()
            Logs(
                log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | Action - Comment History edited '
                    '| Date time - %s' % (
                        history.container.id,
                        request.user,
                        datetime.now(tz=tz).strftime(
                            '%I:%M:%S %p - %d %B %Y')),
                event={
                    "Container ID": history.container.id,
                    "Comments": data.get("comments"),
                },item_id=f"CID_{history.container.id}"
            ).save()
            return Response({
                'data': {
                    'message': "Comment Updated successfully",
                    'status': True
                }
            })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })


# show sku template parts inside sku container
class ShowPartsSkuTemplateView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spare_parts_edit_serializer = SkuContainerInSkuTemplateSerializer

    def get(self, request, id):
        try:

            spareparts_results = SpareTemplates.objects.get(id=id)
            parts_list = []
            parts_obj = spareparts_results.parts.all()
            if parts_obj:
                for part in parts_obj:
                    part_dict = {
                        'id': part.id,
                        'part_name': part.part_name,
                        'quantity': part.quantity,
                        'quantity_requested': 0
                    }
                    parts_list.append(part_dict)
            if spareparts_results:
                parts_result = self.spare_parts_edit_serializer(
                    instance=spareparts_results
                )
                response = {
                    'status': True,
                    'data': {
                        # 'parts_list': parts_result.data,
                        'parts': parts_list
                    },
                    'message': "Data Fetched Successfully"
                }
                return Response(response, status=status.HTTP_200_OK)
        except SpareTemplates.DoesNotExist:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)

    def post(self, request, id):
        try:
            data = request.data
            spare_parts = SpareParts.objects.get(id=id)
            spare_parts.quantity = data.get('quantity')
            if not spare_parts.quantity:
                spare_parts.quantity = None
            spare_parts.save()
            return Response({
                'success': 1,
                'message': 'Data Updated Successfully',
            }, status=status.HTTP_200_OK)
        except SpareParts.DoesNotExist:
            response = {
                'success': False,
                'message': "Unable to update record."
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)


class CreateSpareTemplateAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    product_serializer = ProductSerializer
    sku_serializer = SpareTemplatesSerializer

    def get(self, request):
        template_skus = SpareTemplates.objects.filter(product_name__isnull=False).values_list('product_name__sku', flat=True)
        product_query = Products.objects.exclude(sku__in=template_skus).values('sku', 'name').distinct().order_by('sku')

        product_paginator = PageNumberPagination()
        product_paginator.page_query_param = 'product_page'
        product_paginator.page_size_query_param = 'product_per_page'
        product_paginator.page_size = int(request.GET.get('product_per_page', 25))
        product_result_page = product_paginator.paginate_queryset(product_query, request)

        product_list = [{'sku': obj['sku'] or "None", 'name': obj['name'] or "None"} for obj in product_result_page] if product_result_page else []
        if not request.GET.get('product_page') or request.GET.get('product_page') == '1':
             product_list.insert(0, {'sku': '', 'name': '--'})

        # partlist = SpareParts.objects.filter(
        #     spare_type="SKU_PART"
        # ).values_list('sku', 'part_name').distinct()
        # for part in partlist:
        #     part = list(part)
        #     if part[0] != None and part[1] != None:
        #         part_dict = {"sku": part[0], "name": part[1]}
        #     else:
        #         part[0] = "None" if part[0] == None else str(part[0])
        #         part[1] = "None" if part[1] == None else str(part[1])
        #         part_dict = {"sku": part[0], "name": part[1]}
        #     choice_list_part.append(part_dict)
        # container_list = SpareContainer.objects.all().values('id', 'container_name')
        # product_obj = Products.objects.all()
        # sku_obj = SpareTemplates.objects.all().order_by('-id')
        # if SparePartSettings.objects.first():
        #     spare_status = SparePartSettings.objects.first().status.split(",")
        #     warehouse = SparePartSettings.objects.first().warehouse.split(",")
        # else:
        #     spare_status = []
        #     warehouse = []

        if product_query:
            # pfulllist = self.product_serializer(instance=product_obj, many=True)
            # part_list = self.sku_serializer(instance=sku_obj, many=True)
            # print('under if')
            response = {
                'status': True,
                'data': {
                    # 'part_list': part_list.data,
                    'product_list': product_list,
                    # 'spare_part_list': choice_list_part,
                    # 'container_list': container_list,
                    # 'spare_status': spare_status,
                    # 'warehouse' : warehouse,
                    'total_records': product_query.count(),
                    'page_count': str(product_paginator.page.paginator.num_pages) if product_paginator.page else "0",
                    'next': product_paginator.get_next_link(),
                    'previous': product_paginator.get_previous_link(),
                },
                'message': "Data Fetch Successfully"
            }

            return Response(response, status=status.HTTP_200_OK)
        else:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)

    def post(self, request):
        data = request.data
        template_name = data.get("template_name")
        product_name = data.get("product")
        # --------------------------------------------
        product_instance = Products.objects.filter(sku=product_name).first()
        if product_instance:
            date = timezone.now()
            if not SpareTemplates.objects.filter(product_name=product_instance).exists():
                skutemplate = SpareTemplates.objects.create(
                    template_id=template_name, product_name=product_instance,
                    date_created=date, user_created=request.user,
                    sku=product_name
                )
                part_list = self.sku_serializer(instance=skutemplate)
                SparePartsTracker.objects.create(
                    sku_type="Template",
                    activity="Created",
                    time=date,
                    user=request.user
                )
                Logs(
                    log='| Spare_Parts_Template_Controller_Template_ID_%s | User - %s | Action - Template Created '
                        '| Date time - %s' % (
                            skutemplate.id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Template ID": skutemplate.id,
                        "Template Name": template_name,
                        "Template SKU": product_name
                    } ,item_id=f"TID_{skutemplate.id}"
                ).save()

            else:
                response = {
                    'status': False,
                    'message': "Sku Template already exists for product."
                }
                return Response(response, status=status.HTTP_400_BAD_REQUEST)
            return Response({
                'success': 1,
                'message': 'Template Created Successfully',
                'data': part_list.data
            }, status=status.HTTP_200_OK)
        else:
            response = {
                'status': False,
                'message': "Product Not Found"
            }
            return Response(response, status=status.HTTP_400_BAD_REQUEST)


class CreateSparePartAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request, *args, **kwargs):
        data = request.data
        template_id = data.get("template_id")
        date = timezone.now()

        if request.FILES:
            part_images = request.FILES.getlist('part_image')
            s3_keys = []
        else:
            part_images = []
            s3_keys = data.getlist("part_image", [])

            if isinstance(s3_keys, str):
                raw = s3_keys.strip()
                if raw.startswith("[") and raw.endswith("]"):
                    try:
                        s3_keys = json.loads(raw)
                    except:
                        s3_keys = [raw]
                else:
                    s3_keys = [raw]
            elif not isinstance(s3_keys, list):
                s3_keys = []

        part_length = data.get("part_length") or None
        part_height = data.get("part_height") or None
        part_width  = data.get("part_width") or None
        part_weight = data.get("part_weight") or None
        part_name   = data.get("part_name")
        quantity    = data.get("quantity") or None
        sku         = data.get("sku")

        add_to_existing_containers = (data.get('add_to_existing_containers') == "on")

        try:
            sku_template = SpareTemplates.objects.get(id=template_id)
        except SpareTemplates.DoesNotExist:
            sku_template = None

        try:
            sku_name = SpareParts.objects.get(sku=sku)
        except SpareParts.DoesNotExist:
            if sku_template:
                print(f"Tempalte id = {sku_template.id}")
                spare_part = SpareParts.objects.create(
                    part_name=part_name,
                    user_created=request.user,
                    date_created=date,
                    part_length=part_length,
                    part_height=part_height,
                    part_width=part_width,
                    part_weight=part_weight,
                    quantity=quantity,
                    sku=sku,
                    spare_type="SKU_PART",
                    template_id=template_id,
                    part_id=generate_part_id()
                )
            # Multiple Image Save ---------- Files uploaded
                if part_images:
                    # print(part_image)
                    for image in part_images:
                        image_key, _ = generate_s3_image_key(image, spare_part.id, prefix="sparepart-files", generate_thumb=True)
                        PartsImages.objects.create(
                            part=spare_part,
                            part_image=image_key,
                            user=request.user,
                            date_created=date
                        )
                        Logs(
                            log='| Spare_Parts_Template_Controller_Template_ID_%s | User - %s | Action - New part Image '
                                'Added | Date time - %s' % (
                                    template_id,
                                    request.user,
                                    str(datetime.now(tz=tz).strftime(
                                        '%I:%M:%S %p - %d %B %Y'))),
                            event={
                                "Part Name": part_name,
                                "SKU": sku,
                                "Template Name": sku_template.template_name,
                                "Template ID": template_id,
                                "Image Name": image.name
                            } ,item_id=f"TID_{template_id}"
                        ).save()

                    # Multiple Image Save ---------- S3 keys from presigned upload
                    for key in s3_keys:
                        image_key = normalize_image_key(key)
                        PartsImages.objects.create(
                            part=spare_part,
                            part_image=image_key,
                            user=request.user,
                            date_created=date
                        )
                        Logs(
                            log='| Spare_Parts_Template_Controller_Template_ID_%s | User - %s | Action - New part Image '
                                'Added | Date time - %s' % (
                                    template_id,
                                    request.user,
                                    str(datetime.now(tz=tz).strftime(
                                        '%I:%M:%S %p - %d %B %Y'))),
                            event={
                                "Part Name": part_name,
                                "SKU": sku,
                                "Template Name": sku_template.template_name,
                                "Template ID": template_id,
                                "Image Name": image_key
                            } ,item_id=f"TID_{template_id}"
                        ).save()

                sku_template.parts.add(spare_part)
                sku_template.last_updated_by = request.auth.user
                sku_template.save()

                if add_to_existing_containers:
                    containers_list = SpareContainerParts.objects.filter(template=template_id
                    ).values_list('container', flat=True)
                    containers = set(containers_list)
                    for container in containers:
                        container_obj = SpareContainer.objects.get(id=container)
                        SpareContainerParts.objects.create(part=spare_part, container=container_obj,
                            quantity=spare_part.quantity, quantity_requested=0, template=sku_template)
                Logs(
                    log='| Spare_Parts_Template_Controller_Template_ID_%s | User - %s | Action - New part created and '
                        'Added to template | Date time - %s' % (
                            template_id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Part Name": part_name,
                        "Part Length": part_length,
                        "Part Width": part_width,
                        "Part Weight": part_weight,
                        "Quantity": quantity,
                        "SKU": sku,
                        "Template Name": sku_template.template_name,
                        "Template ID": template_id,
                        "Add to existing Container checkbox": add_to_existing_containers
                    } ,item_id=f"TID_{template_id}"
                ).save()
                SparePartsTracker.objects.create(
                    sku_type="Template",
                    activity="Updated",
                    time=date,
                    user=request.user
                )
                return Response({
                    'data': {'sparepart_id': spare_part.id},
                    'success': 1,
                    'message': 'Sku Part Created Successfully',
                }, status=status.HTTP_200_OK)
            else:
                response = {
                    'status': False,
                    'message': "Sku Template does not exist"
                }
                return Response(response, status=status.HTTP_400_BAD_REQUEST)
        else:
            response = {
                'status': False,
                'message': "Sku name already exist"
            }
            return Response(response, status=status.HTTP_400_BAD_REQUEST)


class RmaPartsListAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    rma_serializer = RmaPartsSerializer

    def get(self, request):
        rma_parts = NewRma.objects.all().order_by('date_issued').exclude(rma_status="Closed")

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page', 25)
        paginator.page_size = int(per_page)

        result_page = paginator.paginate_queryset(rma_parts, request)

        if result_page:
            rma_data = self.rma_serializer(instance=result_page, many=True)

            return Response({
                'status': True,
                'message': "Data Fetched Successfully",
                'data': {
                    'rma_list': rma_data.data,
                    'total_records': rma_parts.count(),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    "next": paginator.get_next_link(),
                    "previous": paginator.get_previous_link(),
                }
            }, status=status.HTTP_200_OK)
        else:
            response = {
                'status': False,
                'message': "No Data Available",
                'data': [],
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)


class PartControllerConstantdataFetchView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def get(self,request):
        bulk_permissions = ['spare_parts | bulk action | Can add bulk action',
                            'spare_parts | bulk action | Bulk Action',
                            'spare_parts | bulk action | Can change bulk action',
                            'spare_parts | bulk action | Can delete bulk action',
                            'spare_parts | bulk action | Can view bulk action',
                            ]

        permissions = Permission.objects.filter(user=request.user)

        permissions_list = []
        for i in permissions:
            permissions_list.append(str(i))

        permissions_list_set = set(permissions_list)
        bulk_permissions_set = set(bulk_permissions)

        common_permission = list(permissions_list_set.intersection(bulk_permissions_set))
        if len(common_permission) == len(bulk_permissions):
            bulk_action = True
        else:
            bulk_action = False

        if SparePartSettings.objects.first():
            spare_status = SparePartSettings.objects.first().status.split(",")
            warehouse = SparePartSettings.objects.first().warehouse.split(",")
        else:
            spare_status = []
            warehouse = []
        updated_by_list1 = list(set(list(
            SpareContainer.objects.exclude(last_updated_by=None).values_list('last_updated_by__username', flat=True))))
        updated_by_list2 = list(
            set(SpecialSpareContainer.objects.exclude(last_updated_by=None).values_list('last_updated_by__username',
                                                                                        flat=True)))
        list_updated_by = updated_by_list1 + updated_by_list2
        created_by_list1 = list(set(list(SpareContainer.objects.values_list('created_user__username', flat=True))))
        created_by_list2 = list(set(SpecialSpareContainer.objects.values_list('created_user__username', flat=True)))
        list_updated_by = updated_by_list1 + updated_by_list2
        list_created_by = created_by_list1 + created_by_list2
        if SparePartSettings.objects.first():
            spare_status = SparePartSettings.objects.first().status.split(",")
        else:
            spare_status = []
        response = {
            'status': True,
            'data': {
                'sku_type': 'sku_container',
                'spare_status': spare_status,
                'list_updated_by': list(set(list_updated_by)),
                'list_created_by': list(set(list_created_by)),
                'bulk_permission': bulk_action,
                'spare_status':spare_status,
                'warehouse': warehouse,
            },
            'message': "Data Fetched Successfully"
        }
        return Response(response, status=status.HTTP_200_OK)


# Todo Creating New API for template listing on, Template controller page.

class TemplateListTemplateController(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    template_serializer = SpareTemplatesSerializer

    def get(self, request):
        try:
            templates = SpareTemplates.objects.all().order_by('-id')
            paginator = PageNumberPagination()
            per_page = request.GET.get('per_page', 25)
            paginator.page_size = int(per_page)

            result_page = paginator.paginate_queryset(templates, request)
            template_result = self.template_serializer(instance=result_page, many=True)
            return Response({
                'status': True,
                'message': "Data Fetched Successfully",
                'data': {
                    'templates_list': template_result.data,
                    'total_records': templates.count(),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    # 'spare_type': "TEMPLATE",
                    "next": paginator.get_next_link(),
                    "previous": paginator.get_previous_link(),
                }
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({
                'status': False,
                'message': str(e),
                'data': []
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def post(self, request):
        try:
            # print(request.data)
            data = request.data
            product_name = data.get('product_name')
            sku = data.get('sku')
            partname = data.get('partname')
            partsku = data.get('partsku')

            templates = SpareTemplates.objects.all()
            if templates:
                if product_name:
                    templates = templates.filter(product_name__name__icontains=product_name)
                if sku:
                    templates = templates.filter(sku__icontains=sku)
                if partname:
                    templates = templates.filter(parts__part_name__icontains=partname)
                if partsku:
                    templates = templates.filter(parts__sku__icontains=partsku)

            templates = templates.order_by('-id').distinct()

            paginator = PageNumberPagination()
            per_page = request.GET.get('per_page', 25)
            paginator.page_size = int(per_page)

            result_page = paginator.paginate_queryset(templates, request)
            template_serializer = self.template_serializer(instance=result_page, many=True)

            return Response({
                'status': True,
                'message': "Data Fetched Successfully",
                'data': {
                    'templates_list': template_serializer.data,
                    'total_records': templates.count(),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    # 'spare_type': "SKU_TEMPLATE",
                    "next": paginator.get_next_link(),
                    "previous": paginator.get_previous_link(),
                }
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({
                'status': False,
                'message': str(e),
                'data': []
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class SpareTemplatePartsListAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    sku_serializer = SparePartsEditSerializer

    def get(self, request, id):
        try:
            template = SpareTemplates.objects.get(id=id)
            partlist = template.parts.all().order_by('-id')

            paginator = PageNumberPagination()
            per_page = request.GET.get('per_page', 25)
            paginator.page_size = int(per_page)

            result_page = paginator.paginate_queryset(partlist, request)

            template_data = self.sku_serializer(instance=template).data
            part_list = self.sku_serializer(instance=result_page, many=True).data

            return Response({
                'status': True,
                'message': "Data Fetch Successfully",
                'data': {
                    'template_data': template_data,
                    'part_list': part_list,
                    'total_records': partlist.count(),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    "next": paginator.get_next_link(),
                    "previous": paginator.get_previous_link(),
                }
            }, status=status.HTTP_200_OK)
        except SpareTemplates.DoesNotExist:
            return Response({
                'status': False,
                'message': "Template Not Found",
                'data': []
            }, status=status.HTTP_404_NOT_FOUND)


class AddSparePartAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        data = request.data
        template_id = data.get('template_id')
        part_id = data.get('part_id')
        add_to_existing_containers = data.get('add_to_existing_containers')
        try:
            sku_template = SpareTemplates.objects.get(id=template_id)
        except SpareTemplates.DoesNotExist:
            sku_template = None
        if sku_template:
            try:
                spare_part = SpareParts.objects.get(id=part_id, spare_type='SKU_PART')
            except SpareParts.DoesNotExist:
                spare_part = None
            if spare_part:
                sku_template.parts.add(spare_part)
                sku_template.last_updated_by = request.auth.user
                sku_template.save()
                if add_to_existing_containers == True:
                    containers_list = SpareContainerParts.objects.filter(template=template_id).values_list('container',
                                                                                                           flat=True)
                    containers = set(containers_list)
                    for container in containers:
                        if container:
                            container_obj = SpareContainer.objects.get(id=container)
                            SpareContainerParts.objects.create(part=spare_part, container=container_obj,
                                quantity=spare_part.quantity, quantity_requested=0)
                SparePartsTracker.objects.create(
                    sku_type="Template",
                    activity="Updated",
                    time=datetime.now(),
                    user=request.user
                )
                Logs(
                    log='| Spare_Parts_Template_Controller_Template_ID_%s | User - %s | '
                        'Action - An existing part added to template | Date time - %s' % (
                            template_id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Part Name": spare_part.part_name,
                        "Template ID": template_id,
                        "Add to existing container checkbox": add_to_existing_containers
                    }, item_id=f"TID_{template_id}"
                ).save()
                return Response({
                    'success': 1,
                    'message': 'Sku Part Added Successfully',
                }, status=status.HTTP_200_OK)
            else:
                response = {
                    'status': False,
                    'message': "Sku Part does not exist"
                }
            return Response(response, status=status.HTTP_400_BAD_REQUEST)
        else:
            response = {
                'status': False,
                'message': "Sku Template does not exist"
            }
            return Response(response, status=status.HTTP_400_BAD_REQUEST)


class ExistingSparePartAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    sparepart_serializer = SparePartsSerializer

    def post(self, request):
        data = request.data
        template_id = data.get('template_id')
        partlist = SpareParts.objects.filter(
            spare_type='SKU_PART'
        ).exclude(templates__id=template_id).order_by('-id')

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page', 25)
        paginator.page_size = int(per_page)

        result_page = paginator.paginate_queryset(partlist, request)

        if result_page:
            part_list = self.sparepart_serializer(instance=result_page, many=True)
            response = {
                'status': True,
                'message': "Data Fetch Successfully",
                'data': {
                    'part_list': part_list.data,
                    'total_records': partlist.count(),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    "next": paginator.get_next_link(),
                    "previous": paginator.get_previous_link(),
                }
            }
            return Response(response, status=status.HTTP_200_OK)
        else:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)

# sku template container edit
class SkuTemplateEditView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spare_parts_edit_serializer = SparePartsTemplateListEditSerializer

    def get(self, request, id):
        try:
            templates_results = SpareTemplates.objects.get(id=id)
            if templates_results:
                parts_result = self.spare_parts_edit_serializer(
                    instance=templates_results
                )
                response = {
                    'status': True,
                    'data': {
                        'parts_list': parts_result.data,
                    },
                    'message': "Data Fetched Successfully"
                }
                return Response(response, status=status.HTTP_200_OK)
        except SpareContainer.DoesNotExist:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)

    def post(self, request, id):
        try:
            data = request.data
            template_obj = SpareTemplates.objects.get(id=id)
            # for item in sku_status.part.parts.all():
            #     item.template_id = data.get('template_id')
            #     item.save()
            # spare_parts = SpareParts.objects.get(id=sku_status.part_id)
            parts_list = template_obj.parts.all()
            for item in parts_list:
                item.part_name = data.get('part_name')
                item.save()

            for item in parts_list:
                item.part_image = request.FILES.get('part_image')
                item.save()

            for item in parts_list:
                item.part_length = data.get('part_length')
                if not item.part_length:
                    item.part_length = None
                item.save()

            for item in parts_list:
                item.part_width = data.get('part_width')
                if not item.part_width:
                    item.part_width = None
                item.save()

            for item in parts_list:
                item.part_weight = data.get('part_weight')
                if not item.part_weight:
                    item.part_weight = None
                item.save()

            for item in parts_list:
                item.quantity = data.get('quantity')
                if not item.quantity:
                    item.quantity = None
                item.save()
            template_obj.template_id = data.get('template_id')
            sku = data.get('sku')

            # if [x.sku for x in parts_list][0] != sku:
            if parts_list.exists() and parts_list[0].sku != sku:
                try:
                    if SpareParts.objects.filter(sku=sku).exists():
                         return Response({
                            'success': False,
                            'message': 'Sku name already exists.',
                        }, status=status.HTTP_404_NOT_FOUND)
                    for item in parts_list:
                        item.sku = sku
                        item.save()
                except SpareParts.DoesNotExist:
                     pass

            template_obj.save()
            SparePartsTracker.objects.create(
                sku_type="Template",
                activity="Updated",
                time=datetime.now(),
                user=request.user
            )
            Logs(log='%s edited %s item at spare part sku template at %s' % (request.user,
                                                                             data.get('template_name'),
                                                                             datetime.now(tz=tz).strftime(
                                                                                 '%I:%M:%S %p - %d %B %Y')),
                 event={
                     "template_name": data.get('template_name'),
                     "name": data.get('part_name'),
                     "status": template_obj.status,
                     "comments": template_obj.comments
                 } ,item_id=f"TID_{id}"
                 ).save()
        except SpareTemplates.DoesNotExist:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)

        return Response({
            'success': 1,
            'message': 'Data Updated Successfully',
        }, status=status.HTTP_200_OK)


# sku template in sku part edit
class SkuTemplatePartEditView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spare_parts_edit_serializer = SparePartsEditSerializer

    def get(self, request, id):
        try:
            spareparts_results = SpareParts.objects.get(id=id)
            if spareparts_results:
                parts_result = self.spare_parts_edit_serializer(
                    instance=spareparts_results
                )
                response = {
                    'status': True,
                    'data': {
                        'parts_list': parts_result.data
                    },
                    'message': "Data Fetched Successfully"
                }
                return Response(response, status=status.HTTP_200_OK)
        except SpareParts.DoesNotExist:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)

    def post(self, request, id):
        try:
            permission_groups=[
                'spareparts_editdelete',
                'sku_user',
                'whs_sku',
                'office_sku',
                'spare_parts_admin'
            ]
            # TODO check user premission here
            if request.user.groups.filter(name__in=permission_groups).exists() \
                or request.user.groups.filter(name__iexact='whs_sku').exists() \
                    or request.user.is_superuser:
                data = request.data
                # print("inside sku template part edit view")
                print(request.data)
                sku = data.get("sku")
                if request.FILES:
                    part_images = request.FILES.getlist('part_image')
                    s3_keys = []
                else:
                    part_images = []
                    s3_keys = data.getlist("part_image", [])

                    if isinstance(s3_keys, str):
                        raw = s3_keys.strip()
                        if raw.startswith("[") and raw.endswith("]"):
                            try:
                                s3_keys = json.loads(raw)
                            except:
                                s3_keys = [raw]
                        else:
                            s3_keys = [raw]
                    elif not isinstance(s3_keys, list):
                        s3_keys = []

                spare_parts = SpareParts.objects.get(id=id, spare_type='SKU_PART')
                spare_parts.part_name = data.get('part_name')
                # spare_parts.template_id = data.get('template_id')
                # spare_parts.part_image = request.FILES.get('part_image')
                spare_parts.status = data.get('spare_part_status')
                spare_parts.part_length = data.get('part_length')
                spare_parts.part_height = data.get('part_height') if data.get('part_height') else None
                spare_parts.part_width = data.get('part_width')
                spare_parts.part_weight = data.get('part_weight')
                spare_parts.quantity = data.get('quantity') or spare_parts.quantity
                spare_parts.last_updated_by = request.auth.user
                spare_parts.save()

                # Update associated template record if needed
                template_id = data.get('template_id')
                if template_id:
                    template = SpareTemplates.objects.filter(id=template_id).first()
                    if template:
                        template.last_updated_by = request.auth.user
                        template.save()

                # Multiple Image Upload for Spare Parts
                if len(part_images) > 0:
                    for image in part_images:
                        if image:
                            image_key, _ = generate_s3_image_key(image, spare_parts.id, prefix="sparepart-files", generate_thumb=True)
                            PartsImages.objects.create(
                                part=spare_parts,
                                part_image=image_key,
                                user=request.user,
                                date_created=datetime.now()
                            )
                            Logs(
                                log='| Spare_Parts_Template/Container_Controller_Part_ID_%s | User - %s | '
                                    'Action - Part Image Added | Date time - %s' % (
                                        spare_parts.id,
                                        request.user,
                                        str(datetime.now(tz=tz).strftime(
                                            '%I:%M:%S %p - %d %B %Y'))),
                                event={
                                    "Part ID": id,
                                    "Part Name": data.get('part_name'),
                                    "Template": data.get('template_name'),
                                    "Part Images": image.name
                                },item_id=f"PID_{id}"
                            ).save()

                # Multiple Image Save ---------- Presigned uploaded S3 keys
                if len(s3_keys) > 0:
                    for key in s3_keys:
                        image_key = normalize_image_key(key)
                        if image_key:
                            PartsImages.objects.create(
                                part=spare_parts,
                                part_image=image_key,
                                user=request.user,
                                date_created=datetime.now()
                            )
                            Logs(
                                log='| Spare_Parts_Template/Container_Controller_Part_ID_%s | User - %s | '
                                    'Action - Part Image Added | Date time - %s' % (
                                        spare_parts.id,
                                        request.user,
                                        str(datetime.now(tz=tz).strftime(
                                            '%I:%M:%S %p - %d %B %Y'))),
                                event={
                                    "Part ID": id,
                                    "Part Name": data.get('part_name'),
                                    "Template": data.get('template_name'),
                                    "Part Images": image_key
                                },item_id=f"PID_{id}"
                            ).save()

                # STOCK UPDATE
                scp_list = SpareContainerParts.objects.filter(part__part_name=spare_parts.part_name)
                total = 0
                for scp in scp_list:
                    total = total + scp.quantity_requested
                spare_parts.requested_quantity = total
                # print(f"TOTAL - {total}, qty - {spare_parts.quantity}")
                if int(total) < int(spare_parts.quantity) or int(total) == int(spare_parts.quantity):
                    spare_parts.stock = "In Stock"
                else:
                    spare_parts.stock = "Need Stock"

                if spare_parts.sku != sku:
                    try:
                        if sku in SpareParts.objects.values_list('sku', flat=True):
                            return Response({
                                'success': False,
                                'message': 'Sku name already exists.',
                            }, status=status.HTTP_404_NOT_FOUND)
                        spare_parts.sku = sku
                    except SpareParts.DoesNotExist:
                        return Response({
                            'success': False,
                            'message': 'Sku name already exists.',
                        }, status=status.HTTP_404_NOT_FOUND)
                if not spare_parts.part_length:
                    spare_parts.part_length = None
                if not spare_parts.part_width:
                    spare_parts.part_width = None
                if not spare_parts.part_weight:
                    spare_parts.part_weight = None
                if not spare_parts.quantity:
                    spare_parts.quantity = None
                if not spare_parts.part_height:
                    spare_parts.part_height = None
                if not spare_parts.status:
                    spare_parts.status = None

                if not getattr(spare_parts, "sku", None):
                    return Response({
                        'success': 0,
                        'message': 'Unable to save spare part: missing SKU.'
                    }, status=status.HTTP_400_BAD_REQUEST)
                spare_parts.save()
                SparePartsTracker.objects.create(
                    sku_type="Template",
                    activity="Updated",
                    time=datetime.now(),
                    user=request.user
                )
                Logs(
                    log='| Spare_Parts_Template/Container_Controller_Part_ID_%s | User - %s | '
                        'Action - Part Edited | Date time - %s' % (
                            spare_parts.id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Part ID": id,
                        "Part Name": data.get('part_name'),
                        "Template": data.get('template_name'),
                        "Part Length": data.get('part_length'),
                        "Part Width": data.get('part_width'),
                        "Part Weight": data.get('part_weight'),
                        "Part Height": data.get('part_height'),
                        "Part Status": data.get('spare_part_status'),
                        "Part Images": request.FILES.get('part_image'),
                        "Quantity": data.get('quantity')
                    },item_id=f"PID_{id}"
                ).save()
                return Response({
                    'status': True,
                    'message': 'Data Updated Successfully',
                }, status=status.HTTP_200_OK)
            else:
                return Response({
                    'success': 0,
                    'message': 'User Permission issue',
                }, status=status.HTTP_401_UNAUTHORIZED)
        except SpareParts.DoesNotExist:
            response = {
                'success': False,
                'message': "Unable to update record."
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)


class SkuTemplateInstruction(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    sku_serializer = SparePartsTemplateInstructionSerializer

    def get(self, request, id):

        try:
            templateinstructions_list = SpareTemplateInstructions.objects.filter(part__id=id)
            print(f"template instruction {len(templateinstructions_list)}")
            if len(templateinstructions_list) >=1:
                templateinstructions_list = SpareTemplateInstructions.objects.filter(part__id=id).last()
                user = templateinstructions_list.user_uploaded.username
                print(f"user {user}")
                date_updated1 = templateinstructions_list.date_uploaded
                date_updated = date_updated1.strftime('%d %b %Y, %I:%M %p')
                print(f"template instruction  {templateinstructions_list}")
                template_instruction_list = self.sku_serializer(instance=templateinstructions_list)
                # print(template_instruction_list)

                response = {
                    'status': True,
                    'data': {
                        'template_data': template_instruction_list.data,
                        'user_uploaded': user,
                        'date_updated': date_updated,
                    },
                    'message': "Data Fetch Successfully"
                }
                return Response(response, status=status.HTTP_200_OK)
            else:
                response = {
                    'status': False,
                    'data': {
                        'template_data': [],
                        'user_uploaded': '',
                        'date_updated': '',
                    },

                }
                return Response(response, status=status.HTTP_200_OK)

        except SpareParts.DoesNotExist:
            response = {
                'status': False,
                'data': [],
                'message': "No Data Available"
            }
            return Response(response, status=status.HTTP_404_NOT_FOUND)


class SparePartsImageUpload(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        data = request.data
        image_type = data.get("image_type")
        part_id = data.get("part_id")
        files = request.FILES.getlist('files')

        # Validation
        if not files or not image_type or not part_id:
             return Response({"error": "Missing files, image_type, or part_id"}, status=400)
        
        # Determine prefix
        prefix = "spareparts"
        spare_part_obj = None
        
        if image_type == "rmaimages":
            prefix = "rmaimages"
        elif image_type == "warehouseimages":
            prefix = "warehouseimages"
        elif image_type == "customerimages":
            prefix = "customerimages"
        elif image_type == "qaimages":
            prefix = "qaimages"
        elif image_type == "officeimages":
            prefix = "officeimages"
        elif image_type == "sparepartfiles":
            prefix = "sparepart-files"
            spare_part_obj = SpareParts.objects.filter(spare_type="SKU_PART", part_id__isnull=False, id=part_id).first()
        elif image_type == "sparecontainerfiles":
            prefix = "sparecontainer-files"
            spare_part_obj = SpareContainer.objects.filter(id=part_id).first()

        # For certain types, we validate existence
        if image_type in ["sparepartfiles", "sparecontainerfiles"] and not spare_part_obj:
             return Response({"data": {"message": f"{part_id} not found for type {image_type}.", "status": False}}, status=400)

        response_data = []

        for file in files:
            try:
                # Centralized helper handles I/O robustness and thumbnail generation
                file_key, thumbnail_key = generate_s3_image_key(file, part_id, prefix=prefix, generate_thumb=True)
                
                response_data.append({
                    "image_key": file_key,
                    "image_name": file.name,
                    "image_type": file.content_type,
                    "thumbnail_key": thumbnail_key
                })

            except Exception as e:
                logger.error(f"Upload failed for {file.name}: {str(e)}")
                pass

        return Response({
            "data": {
                "uploads": response_data,
                "status": True if response_data else False,
                "message": "Upload successful" if response_data else "No files were uploaded"
            }
        })


# ------- Image Delete Spare Parts --------
class SparePartsImageDeleteApiView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            id = request.data.get("id")
            image = PartsImages.objects.filter(id=id).first()
            if image:
                image_name = image.part_image.name

                # 1. Delete Original
                delete_storage_object(image_name)

                # 2. Delete Thumbnail
                name_parts = image_name.rsplit('.', 1)
                if len(name_parts) > 1:
                    thumb_key = f"{name_parts[0]}_thumb.{name_parts[1]}"
                    delete_storage_object(thumb_key)

                image.delete()
                
                Logs(
                    log='| Spare_Parts_Template/Container_Controller_Part_ID_%s | User - %s | '
                        'Action - Part Edited - Image Deleted | Date time - %s' % (
                            image.part.id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Parts Name": image.part.part_name,
                        "Image Name": image_name
                    },item_id=f"PID_{image.part.id}"
                ).save()
                return Response({
                    'data': {
                        'message': "Image and thumbnail deleted successfully",
                        'status': True
                    }
                })
            else:
                return Response({
                    'data': {
                        'message': "Image not found",
                        'status': False
                    }
                })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })

    def delete(self, request):
        # img_id = request.data.get("image_id")
        image_type = request.data.get("image_type")
        file_names = request.data.get("file_names")

        # ---------- GENERIC STORAGE DELETE ----------
        if image_type:
            prefix_map = {
                "rmaimages": "rmaimages",
                "warehouseimages": "warehouseimages",
                "customerimages": "customerimages",
                "qaimages": "qaimages",
                "officeimages": "officeimages",
                "sparepartfiles": "sparepart-files",
                "sparecontainerfiles": "sparecontainer-files",
            }

            if image_type not in prefix_map:
                return Response(
                    {"data": {"message": "Invalid image_type", "status": False}},
                    status=400,
                )

            if not file_names:
                return Response(
                    {"data": {"message": "Missing file_names", "status": False}},
                    status=400,
                )

            if isinstance(file_names, str):
                file_names = [file_names]

            deleted_files = []
            deleted_db_records = []

            try:
                for file_name in file_names:
                    if not file_name:
                        continue

                    image_key = normalize_image_key(file_name)
                    s3_image_deleted = False
                    s3_thumb_deleted = False
                    s3_error = None
                    
                    try:
                        # 1. Delete Original
                        s3_image_deleted = delete_storage_object(file_name)
                        
                        # 2. Delete Thumbnail (derive thumb key)
                        name_parts = image_key.rsplit('.', 1)
                        if len(name_parts) > 1:
                            thumb_key = f"{name_parts[0]}_thumb.{name_parts[1]}"
                        else:
                            thumb_key = f"{image_key}_thumb"
                        
                        s3_thumb_deleted = delete_storage_object(thumb_key)

                        if s3_image_deleted: deleted_files.append(image_key)
                    except Exception as storage_err:
                        s3_error = str(storage_err)
                        logger.error(
                            "[storage] Failed to delete %s or its thumbnail: %s",
                            image_key,
                            s3_error,
                        )

                    if image_type == "sparepartfiles":
                        db_record = PartsImages.objects.filter(part_image__icontains=image_key).first()
                        if db_record:
                            image_id = db_record.id
                            db_record.delete()
                            deleted_db_records.append({
                                "image_type": image_type,
                                "image_id": image_id,
                                "key": image_key,
                                "s3_image_deleted": s3_image_deleted,
                                "s3_thumb_deleted": s3_thumb_deleted,
                                "s3_error": s3_error
                            })
                        else:
                            deleted_db_records.append({
                                "image_type": image_type,
                                "image_id": None,
                                "key": image_key,
                                "message": "Image not found",
                                "s3_image_deleted": s3_image_deleted,
                                "s3_thumb_deleted": s3_thumb_deleted,
                                "s3_error": s3_error
                            })
                    
                    elif image_type == "sparecontainerfiles":
                        db_record = SparePartFiles.objects.filter(images__icontains=image_key).first()
                        if db_record:
                            image_id = db_record.id
                            db_record.delete()
                            deleted_db_records.append({
                                "image_type": image_type,
                                "image_id": image_id,
                                "key": image_key,
                                "s3_image_deleted": s3_image_deleted,
                                "s3_thumb_deleted": s3_thumb_deleted,
                                "s3_error": s3_error
                            })
                        else:
                            deleted_db_records.append({
                                "image_type": image_type,
                                "image_id": None,
                                "key": image_key,
                                "message": "Image not found",
                                "s3_image_deleted": s3_image_deleted,
                                "s3_thumb_deleted": s3_thumb_deleted,
                                "s3_error": s3_error
                            })

                    else:
                        # For other image types (rma, warehouse, customer, qa, office)
                        deleted_db_records.append({
                            "image_type": image_type,
                            "image_id": None,
                            "key": image_key,
                            "message": "Storage image deleted - no DB record found",
                            "s3_image_deleted": s3_image_deleted,
                            "s3_thumb_deleted": s3_thumb_deleted,
                            "s3_error": s3_error
                        })

                    
            except Exception as e:
                return Response(
                    {
                        "data": {
                            "message": f"Deletion failed: {str(e)}",
                            "status": False,
                        }
                    },
                    status=500,
                )

            # Summary stats
            total_processed = len(file_names)
            db_records_deleted_count = sum(
                1 for r in deleted_db_records if r.get("image_id") is not None
            )
            s3_images_deleted_count = sum(1 for r in deleted_db_records if r.get("s3_image_deleted"))
            s3_thumbs_deleted_count = sum(1 for r in deleted_db_records if r.get("s3_thumb_deleted"))

            return Response(
                {
                    "data": {
                        "message": "Images deletion completed successfully",
                        "summary": {
                            "total_requested": total_processed,
                            "db_records_deleted": db_records_deleted_count,
                            "s3_images_deleted": s3_images_deleted_count,
                            "s3_thumbnails_deleted": s3_thumbs_deleted_count
                        },
                        "details": deleted_db_records,
                        "status": True,
                    }
                },
                status=200,
            )

        # # ---------- PART IMAGE DELETE ----------
        # if not img_id:
        #     return Response(
        #         {"data": {"message": "Missing image_id", "status": False}},
        #         status=400,
        #     )

        # image = PartsImages.objects.filter(id=img_id).first()
        # if not image:
        #     return Response(
        #         {"data": {"message": "Image not found in table", "status": False}},
        #         status=404,
        #     )



# UPDATE TEMPLATE NAME NEW API
class UpdateTemplateNameApiView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            data = request.data
            template = SpareParts.objects.filter(id=data.get('id')).first()
            if not template:
                return Response({
                    'data': {
                        'message': "Template not found",
                        'status': False
                    }
                }, status=status.HTTP_404_NOT_FOUND)
            template.template_id = data.get('name')
            template.last_updated_by = request.auth.user
            template.save()
            return Response({
                'data': {
                    'message': "Template Updated successfully",
                    'status': True
                }
            })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })


'''----------------API for Spare Part Settings----------------'''
# SpareContainerSettingsAPIView
# UpdateContainerStatus
# PartSKUListAPIView

# LogBarcodePrintAPIView
class LogBarcodePrintAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            data = request.data.get("data")
            part_sku_name = data.get("part_sku_name")
            part_sku_id = data.get("part_sku_id")
            container_id = data.get("container_id")
            function_name = data.get("function_name")
            log = Logs(
                log='| Spare_Parts_Log_BarcodePrintClick_Container_ID_%s | User - %s | '
                    'Action - PartSKU\'s (part_sku_name - %s, part_sku_id - %s) barcode %s Button clicked | Date time - %s' % (
                        container_id,
                        request.auth.user,
                        part_sku_name,
                        part_sku_id,
                        function_name,
                        str(datetime.now(tz=tz).strftime(
                            '%I:%M:%S %p - %d %B %Y')))
            )
            data["date_added"] = str(datetime.now(tz=tz).strftime(
                '%I:%M:%S %p - %d %B %Y'))
            log.event = data
            log.item_id = f"CID_{container_id}"
            log.save()
            return Response({
                "data": {
                    "message": "Barcode click event logged successfully",
                    "status": True
                }
            })
        except Exception as e:
            return Response({
                "data": {
                    "message": str(e),
                    "status": False
                }
            }, status=status.HTTP_400_BAD_REQUEST)


class SparePartTemplateDeleteAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            if request.user.groups.filter(name__iexact='spareparts_delete').exists() or request.user.is_superuser:
                data = request.data.get("data")
                delete_all = data.get("delete_all")
                template_id = data.get("template_id")
                spare_part_id = data.get("spare_part_id")
                spare_part = SpareParts.objects.filter(spare_type='SKU_PART', id=spare_part_id).first()
                if not delete_all:
                    try:
                        sku_template = SpareTemplates.objects.filter(id=template_id).first()
                    except SpareTemplates.DoesNotExist:
                        sku_template = None
                    if sku_template:
                        if spare_part:
                            # for template in sku_template:
                            sku_template.parts.remove(spare_part)
                            sku_template.last_updated_by = request.auth.user
                            sku_template.save()
                            log = Logs(
                                log='| Spare_Parts_%s | User - %s | '
                                    'Action - Spare part deleted from the template with ID - %s | Date time - %s' % (
                                        spare_part_id,
                                        request.auth.user,
                                        sku_template.id,
                                        str(datetime.now(tz=tz).strftime(
                                            '%I:%M:%S %p - %d %B %Y')))
                            )
                            log.event = data
                            log.item_id = f"PID_{spare_part_id}"
                            log.save()
                            return Response({
                                "data": {
                                    "message": "Spare part deleted successfully from template.",
                                    "status": True
                                }
                            })
                        else:
                            return Response({
                                "data": {
                                    "message": "Spare part not found.",
                                    "status": False
                                }
                            },status=status.HTTP_400_BAD_REQUEST)
                    else:
                        return Response({
                            "data": {
                                "message": "SKU Template not found.",
                                "status": False
                            }
                        },status=status.HTTP_400_BAD_REQUEST)
                else:
                    if spare_part:
                        spare_part.delete()
                        log = Logs(
                            log='| Spare_Parts_%s | User - %s | '
                                'Action - Spare part deleted from all templates | Date time - %s' % (
                                    spare_part_id,
                                    request.auth.user,
                                    str(datetime.now(tz=tz).strftime(
                                        '%I:%M:%S %p - %d %B %Y')))
                        )
                        log.event = data
                        log.item_id = f"CID_{spare_part_id}"
                        log.save()
                        return Response({
                            "data": {
                                "message": "Spare part deleted successfully from all templates.",
                                "status": True
                            }
                        })
                    else:
                        return Response({
                            "data": {
                                "message": "Spare part not found.",
                                "status": False
                            }
                        },status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({
                    "data": {
                        "message": "User permission issue.",
                        "status": False
                    }
                },status=status.HTTP_401_UNAUTHORIZED)
        except Exception as e:
            return Response({
                "data": {
                    "message": str(e),
                    "status": False
                }
            }, status=status.HTTP_400_BAD_REQUEST)

class ReplaceSparePartAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def post(self, request):
        try:
            if request.user.groups.filter(name__iexact='spareparts_replace').exists() or request.user.is_superuser:
                print(request.data)
                data = request.data.get("data")
                old_part_id = data.get("old_part_id")
                new_part_id = data.get("new_part_id")
                template_id = data.get("template_id")
                sku_template = SpareTemplates.objects.filter(id=template_id).first()
                print(f"sku template - {sku_template}")
                if sku_template:
                    spare_part = SpareParts.objects.get(id=old_part_id, spare_type='SKU_PART')
                    new_spare_part = SpareParts.objects.get(id=new_part_id, spare_type='SKU_PART')
                    if spare_part and new_spare_part:
                        sku_template.parts.remove(spare_part)
                        sku_template.parts.add(new_spare_part)
                        containers_list = SpareContainerParts.objects.filter(template=template_id).values_list(
                            'container',
                            flat=True)
                        containers = set(containers_list)
                        print(f"container list - {containers_list}")
                        for container in containers:
                            print("reacher here")
                            if container:
                                container_obj = SpareContainer.objects.get(id=container)
                                spare_container_part = SpareContainerParts.objects.filter(part=spare_part,
                                                          container=container_obj).first()
                                if spare_container_part:
                                    print("saved")
                                    spare_container_part.part=new_spare_part
                                    spare_container_part.save()
                        Logs(
                            log='| Spare_Parts_Template_Controller_Template_ID_%s | User - %s | Action - Spare Part Replaced '
                                ' | Date time - %s' % (
                                    template_id,
                                    request.auth.user,
                                    str(datetime.now(tz=tz).strftime(
                                        '%I:%M:%S %p - %d %B %Y'))),
                            event={
                                "old_spare_part_id": old_part_id,
                                "old_spare_part_name":spare_part.part_name,
                                "new_spare_part_id": new_part_id,
                                "new_spare_part_name": new_spare_part.part_name,
                                "Template Name": sku_template.template_name,
                                "Template ID": template_id,
                            },item_id=f"TID_{template_id}"
                        ).save()
                        return Response({
                            "data": {
                                "message": "Spare part replaced from template successfully",
                                "status": True
                            }
                        })
                    else:
                        return Response({
                            "data": {
                                "message": "Spare part does not exist",
                                "status": False
                            }
                        }, status=status.HTTP_400_BAD_REQUEST)
                else:
                    return Response({
                        "data": {
                            "message": "SKU Template does not exist",
                            "status": False
                        }
                    }, status=status.HTTP_400_BAD_REQUEST)
            else:
                return Response({
                    "data": {
                        "message": "User permission issue.",
                        "status": False
                    }
                },status=status.HTTP_401_UNAUTHORIZED)
        except Exception as e:
            logger.debug(f"Exception occurred in ReplaceSparePartAPIView - {str(e)}")
            return Response({
                "data": {
                    "message": f"Exception occurred - {str(e)}",
                    "status": False
                }
            }, status=status.HTTP_400_BAD_REQUEST)

# Spare part delete
# Spare Container delete
# Spare Sku Template delete
class SpareTemplateDelete(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def delete(self, request, id):
        spare_template = SpareTemplates.objects.filter(id=id).first()
        if spare_template:
            linked_parts = spare_template.parts.all()

            if linked_parts.exists():
                spare_template.parts.clear()
            
            try:
                spare_template.delete()
                Logs(
                    log='%s deleted spare Template with id %s at %s' % (
                        request.user,
                        id,
                        datetime.now(tz=tz).strftime('%I:%M:%S %p - %d %B %Y')
                    ),
                    event={"id": id},
                    item_id=f"TID_{id}"
                ).save()
                response = {
                    'status': True,
                    'message': "Sku Template Deleted Successfully"
                }
                return Response(response, status=status.HTTP_200_OK)
            except:
                response = {
                    'status': False,
                    'message': "Failed to Delete Sku Template"
                }
                return Response(response, status=status.HTTP_400_BAD_REQUEST)
        else:
            response = {
                'status': False,
                'message': "Sku Template does not exist"
            }
            return Response(response, status=status.HTTP_400_BAD_REQUEST)


# Update Parts QTY from edit container
class UpdateSparePartQuantityApiView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def put(self, request):
        try:
            # print(request.GET.get("c_id"))
            container_id = request.GET.get("c_id")
            part_qty = request.data.get('quantity')
            scp_id = request.data.get('scp_id')
            part = SpareParts.objects.filter(id=request.data.get('id')).first()
            # print(f"SCP ID - {scp_id}")
            scp_list = SpareContainerParts.objects.filter(id=scp_id).first()
            if part and scp_list:
                scp_list.quantity = part_qty
                scp_list.save()
                container = scp_list.container
                container.date_updated = datetime.now()
                container.last_updated_by = request.user
                container.save()

                # STOCK UPDATE::::
                scp_list = SpareContainerParts.objects.filter(part__part_name=part.part_name)
                total = 0
                for scp in scp_list:
                    total = total + scp.quantity_requested
                part.requested_quantity = total
                # print(f"TOTAL - {total}, qty - {part.quantity}")
                if int(total) < int(part.quantity) or int(total) == int(part.quantity):
                    part.stock = "In Stock"
                else:
                    part.stock = "Need Stock"
                part.save()
                Logs(
                    log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                        'Action - Container Edited | Date time - %s' % (
                            container.id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Part Name": part.part_name,
                        "Part ID": part.id,
                        "Quantity": part_qty,
                    },item_id=f"CID_{container.id}"
                ).save()
                return Response({
                    'data': {
                        'message': "Updated successfully",
                        'status': True
                    }
                })
            else:
                container = SpareContainer.objects.get(id=container_id)
                test = SpareContainerParts.objects.create(
                    part=part,
                    quantity=part_qty,
                    container=container,
                    quantity_requested=0
                )
                Logs(
                    log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                        'Action - Parts in container Edited | Date time - %s' % (
                            container.id,
                            request.user,
                            datetime.now(tz=tz).strftime(
                                '%I:%M:%S %p - %d %B %Y')),
                    event={
                        "Part Name": part.part_name,
                        "Part ID": part.id,
                        "Quantity": part_qty,
                    },item_id=f"PID_{part.id}"
                ).save()
                return Response({
                    'data': {
                        'message': "New Spare Container Parts created",
                        'status': True
                    }
                })
        except Exception as e:
            return Response({
                'data': {
                    'message': str(e),
                    'status': False
                }
            })


class UpdateSpareContainerPartQuantityApiView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def put(self, request):
        try:
            # print(request.data)
            container_id = request.GET.get("c_id")
            qty_reqs = request.data.get('rqs_qty')
            scp_id = request.data.get('scp_id')

            try:
                if qty_reqs is not None:
                    qty_reqs = int(qty_reqs)
                else:
                    qty_reqs = 0
            except (ValueError, TypeError):
                qty_reqs = 0
            sparecontainerpart = SpareContainerParts.objects.filter(id=scp_id).first()
            if sparecontainerpart and qty_reqs:
                old_qty = sparecontainerpart.quantity_requested
                sparecontainerpart.quantity_requested = qty_reqs
                sparecontainerpart.save()
                container = sparecontainerpart.container
                container.date_updated = datetime.now()
                container.last_updated_by = request.user
                container.save()

                spare_part = SpareParts.objects.filter(part_name=request.data.get('part_name')).first()
            else:
                spare_part = SpareParts.objects.filter(id=request.data.get('id')).first()
                container = SpareContainer.objects.get(id=container_id)
                test = SpareContainerParts.objects.create(
                    part=spare_part,
                    quantity=0,
                    quantity_requested=qty_reqs,
                    container=container,
                )
                return Response({
                    'data': {
                        'message': "New Spare Container Parts created",
                        'status': True
                    }
                })
            # STOCK UPDATE::::
            if spare_part:
                scp_list = SpareContainerParts.objects.filter(part__part_name=spare_part.part_name)
                total = 0
                for scp in scp_list:
                    total = total + (scp.quantity_requested or 0)
                spare_part.requested_quantity = total
                
                try:
                    spare_qty = int(spare_part.quantity)
                except (ValueError, TypeError):
                    spare_qty = 0

                if total <= spare_qty:
                    spare_part.stock = "In Stock"
                else:
                    spare_part.stock = "Need Stock"
                spare_part.save()
            else:
                 return Response({
                    'status': False,
                    'message': "Spare Part not found for stock update"
                }, status=status.HTTP_404_NOT_FOUND)
            Logs(
                log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                    'Action - Parts in container Edited | Date time - %s' % (
                        container.id,
                        request.user,
                        datetime.now(tz=tz).strftime(
                            '%I:%M:%S %p - %d %B %Y')),
                event={
                    "Part Name": spare_part.part_name,
                    "Part ID": spare_part.id,
                    "Quantity Requested": qty_reqs,

                },item_id=f"PID_{spare_part.id}"
            ).save()
            SparePartsTracker.objects.create(
                sku_type="Container",
                activity="Updated",
                time=datetime.now(),
                user=request.user
            )
            return Response({
                'status': True,
                'message': "Updated successfully"
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({
                'status': False,
                'message': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

'''----------------New Rest APIs for Spare Part, Template and Container----------------'''


class TemplatesAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    template_serializer = SpareTemplatesSerializer

    def get(self, request):
        product_name = request.GET.get('product_name')
        sku = request.GET.get('sku')
        partname = request.GET.get('partname')
        partsku = request.GET.get('partsku')
        global_search = request.GET.get('global_search')

        templates = SpareTemplates.objects.all()
        if global_search:
            templates = templates.filter(
                Q(template_name__icontains=global_search) |
                Q(product_name__name__icontains=global_search) |
                Q(product_name__sku__icontains=global_search) |
                Q(parts__part_name__icontains=global_search) |
                Q(parts__sku__icontains=global_search)
            )
        if product_name:
            templates = templates.filter(product_name__name__icontains=product_name)
        if sku:
            templates = templates.filter(product_name__sku=sku)
        if partname:
            templates = templates.filter(parts__part_name__icontains=partname)
        if partsku:
            templates = templates.filter(parts__sku=partsku)

        templates = templates.order_by('-id').distinct()

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page', 25)
        paginator.page_size = int(per_page)

        result_page = paginator.paginate_queryset(templates, request)
        templates_result = self.template_serializer(instance=result_page, many=True)

        return Response({
            'status': True,
            'message': "Data Fetched Successfully",
            'data': {
                'templates_list': templates_result.data,
                'total_records': templates.count(),
                'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                'next': paginator.get_next_link(),
                'previous': paginator.get_previous_link(),
            }
        }, status=status.HTTP_200_OK)

    def post(self, request):
        data = request.data
        template_name = data.get("template_name")
        product_sku = data.get("product_sku")

        if not template_name:
            return Response({'status': False, 'message': "Template Name is required"}, status=status.HTTP_400_BAD_REQUEST)

        if not product_sku:
            return Response({'status': False, 'message': "Product SKU is required"}, status=status.HTTP_400_BAD_REQUEST)

        product_instance = Products.objects.filter(sku=product_sku).first()
        if not product_instance:
            return Response({'status': False, 'message': "Product Not Found"}, status=status.HTTP_400_BAD_REQUEST)

        if SpareTemplates.objects.filter(product_name=product_instance).exists():
            return Response({'status': False, 'message': "Sku Template already exists for product."}, status=status.HTTP_400_BAD_REQUEST)

        date = timezone.now()
        skutemplate = SpareTemplates.objects.create(
            template_name=template_name, product_name=product_instance,
            date_created=date, user_created=request.user,
            sku=product_sku
        )

        SparePartsTracker.objects.create(sku_type="Template", activity="Created", time=date, user=request.user)
        Logs(
            log=f'| Spare_Parts_Template_Controller_Template_ID_{skutemplate.id} | User - {request.user} | Action - Template Created | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
            event={"Template ID": skutemplate.id, "Template Name": template_name, "Template SKU": product_sku},
            item_id=f"TID_{skutemplate.id}"
        ).save()

        return Response({
            'status': True,
            'message': 'Template Created Successfully',
            'data': self.template_serializer(instance=skutemplate).data
        }, status=status.HTTP_201_CREATED)

class TemplateDetailAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    template_serializer = SpareTemplatesSerializer

    def get(self, request, id):
        try:
            template = SpareTemplates.objects.get(id=id)
            serializer = self.template_serializer(instance=template)
            return Response({
                'status': True,
                'message': 'Data Fetched Successfully',
                'data': serializer.data
            }, status=status.HTTP_200_OK)
        except SpareTemplates.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Template not found'
            }, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id):
        try:
            template = SpareTemplates.objects.get(id=id)
            template_name = request.data.get('template_name')

            if not template_name:
                return Response({
                    'status': False,
                    'message': 'template_name is required'
                }, status=status.HTTP_400_BAD_REQUEST)

            template.template_name = template_name
            template.last_updated_by = request.user
            template.date_updated = timezone.now()
            template.save()

            Logs(
                log=f'| Spare_Parts_Template_Controller_Template_ID_{template.id} | User - {request.user} | Action - Template Updated | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={"Template ID": template.id, "Template Name": template_name},
                item_id=f"TID_{template.id}"
            ).save()
            
            return Response({
                'status': True,
                'message': 'Template Updated Successfully',
                'data': self.template_serializer(instance=template).data
            }, status=status.HTTP_200_OK)
        except SpareTemplates.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Template not found'
            }, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, id):
        try:
            template = SpareTemplates.objects.get(id=id)
            linked_parts = template.parts.all()

            if linked_parts.exists():
                template.parts.clear()

            template.delete()

            Logs(
                log=f'{request.user} deleted spare Template with id {id} at {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={"id": id},
                item_id=f"TID_{id}"
            ).save()

            return Response({
                'status': True,
                'message': 'Template Deleted Successfully'
            }, status=status.HTTP_200_OK)
        except SpareTemplates.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Template not found'
            }, status=status.HTTP_404_NOT_FOUND)

class TemplatePartsAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spareparts_edit_serializer = SparePartsEditSerializer

    def get(self, request, id):
        try:
            template = SpareTemplates.objects.filter(id=id).first()
            if not template:
                return Response({
                    'status': False,
                    'message': 'Template not found'
                }, status=status.HTTP_404_NOT_FOUND)
            template_parts_list = template.parts.all().order_by('-id')

            paginator = PageNumberPagination()
            per_page = request.GET.get('per_page', 25)
            paginator.page_size = int(per_page)

            result_page = paginator.paginate_queryset(template_parts_list, request)
            sparepart_list = self.spareparts_edit_serializer(instance=result_page, many=True).data

            return Response({
                'status': True,
                'message': "Data Fetch Successfully",
                'data':{
                    'template_parts': sparepart_list,
                    'total_records': len(template_parts_list),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    "next": paginator.get_next_link(),
                    "previous": paginator.get_previous_link()
                }
            }, status=status.HTTP_200_OK)
        except SpareParts.DoesNotExist:
            return Response({'status': False, 'message': "Template Not Found", 'data': []}, status=status.HTTP_404_NOT_FOUND)

    def post(self, request, id):
        data = request.data
        part_id = data.get('part_id')
        add_to_existing_containers = data.get('add_to_existing_containers') == "on" or data.get('add_to_existing_containers') == 'True' or data.get('add_to_existing_containers') == "true"
        date = timezone.now()

        if not part_id:
            return Response({'status': False, 'message': "Part ID is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            template = SpareTemplates.objects.get(id=id)
        except SpareTemplates.DoesNotExist:
            return Response({'status': False, 'message': "Template Not Found"}, status=status.HTTP_404_NOT_FOUND)

        try:
            part_id = int(part_id)
        except (ValueError, TypeError):
            return Response({'status': False, 'message': "Invalid Part ID. Must be a number."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            spare_part = SpareParts.objects.get(id=part_id, spare_type='SKU_PART')
        except (SpareParts.DoesNotExist, ValueError):
            return Response({'status': False, 'message': "Spare Part does not exist"}, status=status.HTTP_404_NOT_FOUND)

        template.parts.add(spare_part)
        template.last_updated_by = request.user
        template.save()

        if add_to_existing_containers:
            containers = set(SpareContainerParts.objects.filter(template=id).values_list('container', flat=True))
            for container_id in containers:
                if container_id:
                    container_obj = SpareContainer.objects.get(id=container_id)
                    SpareContainerParts.objects.get_or_create(part=spare_part, container=container_obj, defaults={'quantity': spare_part.quantity or 0, 'quantity_requested': 0, 'template': template})

        SparePartsTracker.objects.create(sku_type="Template", activity="Updated", time=date, user=request.user)
        Logs(
            log=f'| Spare_Parts_Template_Controller_Template_ID_{id} | User - {request.user} | Action - Part added to template | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
            event={"Part Name": spare_part.part_name, "SKU": spare_part.sku, "Template ID": id, "Add to existing Container checkbox": add_to_existing_containers},
            item_id=f"TID_{id}"
        ).save()

        return Response({'status': True, 'message': 'Template Part Added Successfully', 'data': {'sparepart_id': spare_part.id}}, status=status.HTTP_200_OK)

class TemplateAvailablePartsAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    sparepart_serializer = SparePartsSerializer

    def get(self, request, id):
        try:
            # Check if template exists
            try:
                SpareTemplates.objects.get(id=id)
            except SpareTemplates.DoesNotExist:
                return Response({'status': False, 'message': 'Template Not Found'}, status=status.HTTP_404_NOT_FOUND)

            global_search = request.GET.get('global_search')
            sort = request.GET.get('sort')
            table_column = request.GET.get('table_column')

            # Get all SKU_PARTs that are NOT in this template
            # 'parts' is the ManyToMany relationship. 
            # exclude(templates__id=id) finds all parts where the reverse relation doesn't contain this template ID.
            parts_query = SpareParts.objects.filter(spare_type='SKU_PART').exclude(templates__id=id)

            if global_search:
                parts_query = parts_query.filter(
                    Q(part_name__icontains=global_search) |
                    Q(sku__icontains=global_search) |
                    Q(status__icontains=global_search)
                )

            if sort and table_column:
                if sort == "desc":
                    parts_query = parts_query.order_by(f"-{table_column}")
                else:
                    parts_query = parts_query.order_by(table_column)
            else:
                parts_query = parts_query.order_by('-id')

            paginator = PageNumberPagination()
            per_page = request.GET.get('per_page', 25)
            paginator.page_size = int(per_page)
            result_page = paginator.paginate_queryset(parts_query, request)

            parts_list = self.sparepart_serializer(instance=result_page, many=True)

            return Response({
                'status': True,
                'message': "Data Fetched Successfully",
                'data': {
                    'part_list': parts_list.data,
                    'total_records': parts_query.count(),
                    'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                    'next': paginator.get_next_link(),
                    'previous': paginator.get_previous_link(),
                }
            }, status=status.HTTP_200_OK)

        except SpareParts.DoesNotExist:
            return Response({'status': False, 'message': "Template Not Found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({'status': False, 'message': f"Internal Server Error: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class TemplatePartDetailAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spareparts_edit_serializer = SparePartsEditSerializer

    def get(self, request, id, part_id):
        try:
            template = SpareTemplates.objects.get(id=id)
            spare_part = template.parts.filter(id=part_id, spare_type='SKU_PART').first()

            if not spare_part:
                return Response({'status': False, 'message': "Part not found in template"}, status=status.HTTP_404_NOT_FOUND)

            serializer = self.spareparts_edit_serializer(instance=spare_part)
            return Response({
                'status': True,
                'message': 'Data Fetched Successfully',
                'data': serializer.data
            }, status=status.HTTP_200_OK)
        except SpareParts.DoesNotExist:
            return Response({'status': False, 'message': "Template Not Found"}, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id, part_id):
        try:
            permission_groups=[
                'spareparts_editdelete',
                'sku_user',
                'whs_sku',
                'office_sku',
                'spare_parts_admin'
            ]
            if request.user.groups.filter(name__in=permission_groups).exists() \
                or request.user.groups.filter(name__iexact='whs_sku').exists() \
                    or request.user.is_superuser:
                template = SpareTemplates.objects.get(id=id)
                spare_part = template.parts.filter(id=part_id, spare_type='SKU_PART').first()

                if not spare_part:
                    return Response({'status': False, 'message': "Part not found in template"}, status=status.HTTP_404_NOT_FOUND)

                data = request.data
                sku = data.get("sku")

                part_images = request.FILES.getlist('part_image') if request.FILES else []
                s3_keys = data.getlist("part_image", []) if not part_images else []

                if part_images:
                    s3_keys = []
                else:
                    s3_keys = data.get("part_image", [])
                    if isinstance(s3_keys, str):
                        raw = s3_keys.strip()
                        if raw.startswith("[") and raw.endswith("]"):
                            try:
                                s3_keys = json.loads(raw)
                            except:
                                s3_keys = [raw]
                        else:
                            s3_keys = [raw]
                    elif not isinstance(s3_keys, list):
                        s3_keys = []

                # Update core fields
                if 'part_name' in data:
                    spare_part.part_name = data.get('part_name')
                if 'status' in data:
                    spare_part.status = data.get('status')
                if 'part_length' in data:
                    spare_part.part_length = data.get('part_length')
                if 'part_height' in data:
                    spare_part.part_height = data.get('part_height')
                if 'part_width' in data:
                    spare_part.part_width = data.get('part_width')
                if 'part_weight' in data:
                    spare_part.part_weight = data.get('part_weight')
                if 'quantity' in data:
                    spare_part.quantity = data.get('quantity')

                spare_part.template_id = template.id
                spare_part.last_updated_by = request.user
                spare_part.date_updated = timezone.now()

                # Multiple Image Upload
                if len(part_images) > 0:
                    for image in part_images:
                        if image:
                            image_key, _ = generate_s3_image_key(image, spare_part.id, prefix="sparepart-files", generate_thumb=True)
                            PartsImages.objects.create(
                                part=spare_part, part_image=image_key,
                                user=request.user, date_created=datetime.now()
                            )
                            Logs(
                                log=f"| Spare_Parts_Template/Part_ID_{spare_part.id} | User - {request.user} | Action - Part Image Added | Date time - {datetime.now(tz=tz).strftime('%I:%M:%S %p - %d %B %Y')}",
                                event={"Part ID": id, "Part Name": data.get('part_name'), "Template": template.id, "Part Images": image.name},
                                item_id=f"PID_{id}"
                            ).save()

                # Multiple S3 Keys Save
                if len(s3_keys) > 0:
                    for key in s3_keys:
                        image_key = normalize_image_key(key)
                        if image_key:
                            PartsImages.objects.create(
                                part=spare_part, part_image=image_key,
                                user=request.user, date_created=datetime.now()
                            )
                            Logs(
                                log=f"| Spare_Parts_Template/Part_ID_{spare_part.id} | User - {request.user} | Action - Part Image Added | Date time - {datetime.now(tz=tz).strftime('%I:%M:%S %p - %d %B %Y')}",
                                event={"Part ID": id, "Part Name": data.get('part_name'), "Template": template.id, "Part Images": image.name},
                                item_id=f"PID_{id}"
                            ).save()

                # STOCK UPDATE
                scp_list = SpareContainerParts.objects.filter(part__part_name=spare_part.part_name)
                total = 0
                for scp in scp_list:
                    total = total + scp.quantity_requested
                spare_part.requested_quantity = total
                if int(total) <= int(spare_part.quantity or 0):
                    spare_part.stock = "In Stock"
                else:
                    spare_part.stock = "Need Stock"

                # SKU check logic
                if sku and spare_part.sku != sku:
                    if SpareParts.objects.filter(sku=sku).exists():
                        return Response({'status': False, 'message': 'Sku name already exists.'}, status=status.HTTP_400_BAD_REQUEST)
                    spare_part.sku = sku

                if not spare_part.part_length:
                    spare_part.part_length = None
                if not spare_part.part_width:
                    spare_part.part_width = None
                if not spare_part.part_weight:
                    spare_part.part_weight = None
                if not spare_part.quantity:
                    spare_part.quantity = None
                if not spare_part.part_height:
                    spare_part.part_height = None
                if not spare_part.status:
                    spare_part.status = None

                if not getattr(spare_part, "sku", None):
                    return Response({
                        'success': 0,
                        'message': 'Unable to save spare part: missing SKU.'
                    }, status=status.HTTP_400_BAD_REQUEST)
                spare_part.save()

                # Tracker entry
                SparePartsTracker.objects.create(
                    sku_type="Template", activity="Updated",
                    time=datetime.now(), user=request.user
                )

                Logs(
                    log=f'| Spare_Parts_Template/Part_ID_{spare_part.id} | User - {request.user} | '
                        f'Action - Part Edited | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                    event={
                        "Part ID": spare_part.id, "Part Name": spare_part.part_name, "Template": template.id, "Part Length": spare_part.part_length,
                        "Part Width": spare_part.part_width, "Part Weight": spare_part.part_weight, "Part Height": spare_part.part_height,
                        "Part Status": spare_part.status, "Part Images": request.FILES.get('part_image'), "Quantity": data.get('quantity')
                    },
                    item_id=f"PID_{id}"
                ).save()
                
                return Response({
                    'status': True,
                    'message': 'Template Part Updated Successfully',
                    'data': self.spareparts_edit_serializer(instance=spare_part).data
                }, status=status.HTTP_200_OK)
            else:
                return Response({
                    'status': False,
                    'message': 'User Permission issue',
                }, status=status.HTTP_403_FORBIDDEN)
        except Exception as e:
            return Response({'status': False, 'message': f"Internal Server Error: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def delete(self, request, id, part_id):
        try:
            if not (request.user.groups.filter(name__iexact='spareparts_delete').exists() or request.user.is_superuser):
                return Response({'status': False, 'message': "Permission Denied"}, status=status.HTTP_403_FORBIDDEN)

            template = SpareTemplates.objects.get(id=id)
            spare_part = SpareParts.objects.get(id=part_id, spare_type='SKU_PART')

            if not template:
                return Response({'status': False, 'message': "Template Not Found"}, status=status.HTTP_404_NOT_FOUND)
            if not spare_part:
                return Response({'status': False, 'message': "Part Not Found"}, status=status.HTTP_404_NOT_FOUND)

            template.parts.remove(spare_part)
            template.last_updated_by = request.user
            template.save()

            Logs(
                log=f'| Spare_Parts_{part_id} | User - {request.user} | Action - Part deleted from the template ID - {id} | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={"Part ID": part_id, "Template ID": id},
                item_id=f"PID_{part_id}"
            ).save()

            return Response({'status': True, 'message': 'Part removed from template successfully'}, status=status.HTTP_200_OK)
        except SpareTemplates.DoesNotExist:
            return Response({'status': False, 'message': "Template or Part Not Found"}, status=status.HTTP_404_NOT_FOUND)


class ContainersAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    container_serializer = NewSkuContainerSerializer
    special_container_serializer = SpecialSpareContainerSerializer

    def get(self, request):
        try:
            exclude_status = ['Closed', 'Completed']
            global_search = request.GET.get('global_search')

            # --- Expanded Filters ---
            # sku_type = request.GET.get('sku_type', 'sku_container')
            sku = request.GET.get('sku')
            rma = request.GET.get('rma')
            warehouse = request.GET.get('warehouse')
            part_name = request.GET.get('part_name')
            container_id_filter = request.GET.get('container_id')
            stock_status = request.GET.get('stock_status')
            sku_status = request.GET.getlist('status') # multi-select
            spare_status_query = request.GET.get('spare_status') # potentially single select or alias
            templatesku = request.GET.get('templatesku')
            template_name = request.GET.get('template_name')
            container_name = request.GET.get('container_name')
            comments = request.GET.get('comments')
            location = request.GET.get('location')
            last_updated_by = request.GET.get('last_updated_by')
            created_by = request.GET.get('created_by')
            last_updated_date_start = request.GET.get('last_updated_date_start')
            last_updated_date_end = request.GET.get('last_updated_date_end')
            created_date_start = request.GET.get('created_date_start')
            created_date_end = request.GET.get('created_date_end')
            per_page = request.GET.get('per_page', 25)
            sort_order = request.GET.get('sort_order', 'desc')
            sort_column = request.GET.get('sort_column')
            page = request.GET.get('page', 1)

            # --- Initialization ---
            paginator = PageNumberPagination()
            try:
                paginator.page_size = int(per_page)
            except (ValueError, TypeError):
                paginator.page_size = 25

            # Combine status filters
            if spare_status_query and spare_status_query not in sku_status:
                sku_status.append(spare_status_query)

            # Date conversions
            def parse_date(date_str):
                if not date_str: return None
                try: return datetime.strptime(date_str, '%d-%m-%Y').strftime('%Y-%m-%d')
                except ValueError: 
                    try: return datetime.strptime(date_str, '%Y-%m-%d').strftime('%Y-%m-%d')
                    except ValueError: return None

            lud_start = parse_date(last_updated_date_start)
            lud_end = parse_date(last_updated_date_end)
            cd_start = parse_date(created_date_start)
            cd_end = parse_date(created_date_end)


            combined_result = []
            total_record = 0

            # --- SKU Container Filtering ---
            container_qs = SpareContainer.objects.all()
            special_qs = SpecialSpareContainer.objects.all()

            # Basic Filters - SpareContainer
            if global_search:
                container_qs = container_qs.filter(
                    Q(container_name__icontains=global_search) |
                    Q(status__icontains=global_search) |
                    Q(location__icontains=global_search)
                )
            if sku:
                container_qs = container_qs.filter(template__parts__sku__icontains=sku.strip())
            if part_name:
                container_qs = container_qs.filter(template__parts__part_name__icontains=part_name.strip())
            if container_name:
                container_qs = container_qs.filter(container_name__icontains=container_name.strip())
            if sku_status:
                container_qs = container_qs.filter(status__in=sku_status)
            else:
                container_qs = container_qs.exclude(status__in=exclude_status)
            if rma:
                container_qs = container_qs.filter(rma__rma_id=rma)
            if lud_start:
                container_qs = container_qs.filter(date_updated__date__gte=lud_start)
            if lud_end:
                container_qs = container_qs.filter(date_updated__date__lte=lud_end)
            if cd_start:
                container_qs = container_qs.filter(date_created__date__gte=cd_start)
            if cd_end:
                container_qs = container_qs.filter(date_created__date__lte=cd_end)
            if location:
                container_qs = container_qs.filter(location__icontains=location.strip())
            if container_id_filter and container_id_filter.isdigit():
                container_qs = container_qs.filter(id=container_id_filter)
            if warehouse:
                container_qs = container_qs.filter(warehouse=warehouse)
            if last_updated_by:
                container_qs = container_qs.filter(last_updated_by__username=last_updated_by)
            if created_by:
                container_qs = container_qs.filter(created_user__username=created_by)

            # Template filters for SpareContainer
            if templatesku:
                if isinstance(templatesku, list):
                    # implement logic for multiple templates
                    container_qs = container_qs.filter(template__sku__in=templatesku)
                else:
                    container_qs = container_qs.filter(template__sku__icontains=templatesku)
            if template_name:
                container_qs = container_qs.filter(template__template_name__icontains=template_name)

            # Basic Filters - SpecialSpareContainer
            if global_search:
                special_qs = special_qs.filter(
                    Q(container_name__icontains=global_search) |
                    Q(status__icontains=global_search) |
                    Q(location__icontains=global_search)
                )
            if container_id_filter:
                special_qs = special_qs.filter(scid=str(container_id_filter).upper())
            if container_name:
                special_qs = special_qs.filter(container_name__icontains=container_name.strip())
            if sku_status:
                special_qs = special_qs.filter(status__in=sku_status)
            else:
                special_qs = special_qs.exclude(status__in=exclude_status)
            if rma:
                special_qs = special_qs.filter(rma__rma_id=rma)
            if lud_start:
                special_qs = special_qs.filter(date_updated__date__gte=lud_start)
            if lud_end:
                special_qs = special_qs.filter(date_updated__date__lte=lud_end)
            if cd_start:
                special_qs = special_qs.filter(date_created__date__gte=cd_start)
            if cd_end:
                special_qs = special_qs.filter(date_created__date__lte=cd_end)
            if location:
                special_qs = special_qs.filter(location__icontains=location.strip())
            if warehouse:
                special_qs = special_qs.filter(warehouse=warehouse)
            if last_updated_by:
                special_qs = special_qs.filter(last_updated_by__username=last_updated_by)
            if created_by:
                special_qs = special_qs.filter(created_user__username=created_by)

            # Python-side filtering for Special Containers (JSON mapping)
            def filter_special(qs, sku, part_name, templatesku):
                results = []
                for sc in qs:
                    try:
                        parts_data = json.loads(str(sc.part).replace("'", '"')) if sc.part else []
                    except: parts_data = []
                    
                    include = True
                    if sku:
                        include = any(part.get('sku') == sku.strip() for part in parts_data)
                    if part_name and include:
                        include = any(part_name.strip().lower() in part.get('part_name','').lower() for part in parts_data)

                    # Template match for special
                    if templatesku and include:
                        if isinstance(templatesku, list):
                            include = any(part.get('sku') in templatesku for part in parts_data)
                        else:
                            include = any(templatesku.strip() in part.get('sku','') for part in parts_data)
                    
                    if include: results.append(sc)
                return results

            special_container_list = filter_special(special_qs, sku, part_name, templatesku) if (sku or part_name or templatesku) else list(special_qs)

            # Python-side filtering for comments and stock_status
            container_list = list(container_qs)
            if comments:
                container_list = [c for c in container_list if c.get_comment(comments) != False]
                special_container_list = [c for c in special_container_list if c.get_comment(comments) != False]

            if stock_status:
                def check_stock(container, req):
                    has_in = False
                    has_need = False
                    if isinstance(container, SpareContainer):
                        if container.template:
                            parts = container.template.parts.all()
                            for part in parts:
                                scp = SpareContainerParts.objects.filter(part=part, container=container).first()
                                if scp:
                                    if (scp.quantity or 0) > 0: has_in = True
                                    if (scp.quantity_requested or 0) > 0: has_need = True
                    else: # Special
                        try:
                            parts_data = json.loads(str(container.part).replace("'", '"')) if container.part else []
                            for part in parts_data:
                                if int(part.get('quantity', 0) or 0) > 0: has_in = True
                                if int(part.get('quantity_requested', 0) or 0) > 0: has_need = True
                        except: pass
                    
                    if req == "In Stock": return has_in
                    if req == "Need Stock": return has_need
                    return True

                # container_list = [container for container in container_list if check_stock(container, stock_status)]
                special_container_list = [special_container for special_container in special_container_list if check_stock(special_container, stock_status)]

            # container_list Serialization
            container_data = self.container_serializer(container_list, many=True).data
            special_container_data = self.special_container_serializer(special_container_list, many=True).data
            combined_result = container_data + special_container_data
            total_record = len(combined_result)

            # --- Sorting ---
            if sort_column:
                is_rev = (sort_order == 'desc')
                def get_sort_key(item):
                    val = item.get(sort_column)
                    return str(val).lower() if val is not None else ""
                try: combined_result.sort(key=get_sort_key, reverse=is_rev)
                except: pass

            # --- Pagination ---
            p_data = paginator.paginate_queryset(combined_result, request)

            # --- Final Response ---
            final_data = {
                'container_list': p_data if p_data else [],
                'total_records': total_record,
                'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                'next': paginator.get_next_link(),
                'previous': paginator.get_previous_link(),
            }

            return Response({'status': True, 'message': "Data Fetch Successfully", 'data': final_data}, status=status.HTTP_200_OK)

        except Exception as e:
            return Response({'status': False, 'message': f"Internal Server Error: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def post(self, request):
        try:
            # Logic from CreateSpareContainerAPIView.post
            data = request.data
            container_name = data.get('container_name')
            part_number = data.get("part_number")
            container_status = data.get("status")
            location = data.get('location', '')
            warehouse = data.get('warehouse', '')
            template_id = data.get("template_id")
            parts = data.get("parts")
            comments = data.get("comments")
            rma_id = data.get("rma_id")
            date = timezone.now()

            if rma_id:
                rma = NewRma.objects.filter(rma_id=rma_id).first()
            else:
                rma = None
            print(f"rma_id - {rma_id}\n RMA - {rma}")

            # Validate required fields before creating container
            if not container_name:
                return Response({'status': False, 'message': 'Container name is required.'}, status=status.HTTP_400_BAD_REQUEST)
            if not template_id:
                return Response({'status': False, 'message': 'Template ID is required.'}, status=status.HTTP_400_BAD_REQUEST)
            if not isinstance(parts, list):
                return Response({'status': False, 'message': 'Parts are required in a list format.'}, status=status.HTTP_400_BAD_REQUEST)


            template_obj = SpareTemplates.objects.filter(id=template_id).first()
            if not template_obj:
                return Response({'status': False, 'message': f'Template ({template_id}) does not exist.'}, status=status.HTTP_400_BAD_REQUEST)

            # Safe comment parsing
            comment = ""
            if comments and isinstance(comments, str):
                if comments.startswith('<p>') and comments.endswith('</p>'):
                    comment = comments[3:-4]
                else:
                    comment = comments

            sparecontainer = SpareContainer.objects.create(
                container_name=container_name,
                created_user=request.user,
                location=location,
                warehouse = warehouse,
                status=container_status,
                comments=comment,
                date_created=date,
                template=template_obj,
                rma=rma,
                part_number=part_number,
                last_updated_by=request.user
            )

            SparePartsTracker.objects.create(
                sku_type="Container",
                activity="Created",
                time=date,
                user=request.user
            )
            # PORPI - Pending OR Pending with Issues
            if container_status == "Pending" or container_status == "Pending with Issues":
                SparePartsTracker.objects.create(
                    sku_type="PORPI",
                    activity=container_status,
                    time=datetime.now(),
                    user=request.user
                )

            # Updating Quantity and requested quantity.
            # quantity_requested = []

            # for part in parts:
            #     quantity_requested.append(f'{part["part_name"]} || {part["quantity_requested"]}')

            for item in parts:
                if not isinstance(item, dict):
                    continue
                part_id = item.get('id')
                qty = item.get("quantity")
                qty_req = item.get("quantity_requested")

                if part_id is None or qty_req is None or qty is None:
                    continue # Or collect errors
                    # return Response({
                    #     'status': False,
                    #     'message': 'Part ID, Quantity Requested and Quantity are required.'
                    # }, status=status.HTTP_400_BAD_REQUEST)

                try:
                    qty = int(qty)
                    qty_req = int(qty_req)
                except (ValueError, TypeError):
                    continue

                try:
                    part_obj = SpareParts.objects.get(id=part_id)
                except SpareParts.DoesNotExist:
                    logger.error(f'Part ({part_id}) does not exist.')
                    continue
                    # return Response({
                    #     'status': False,
                    #     'message': f'Part ({part_id}) does not exist.'
                    # }, status=status.HTTP_400_BAD_REQUEST)

                container_part = SpareContainerParts.objects.create(
                    part=part_obj,
                    quantity=qty,
                    container=sparecontainer,
                    template=template_obj,
                    quantity_requested=qty_req
                )

                # UPDATING STOCK, QUANTITY AND QUANTITY REQUESTED
                # When the part is added to a container, the actual qty should get reduced to the requested qty
                if part_obj and qty_req:
                    # UPDATING STOCK VALUE FOR THE SPARE PARTS
                    scp_list = SpareContainerParts.objects.filter(part__part_name=part_obj.part_name)
                    total = 0
                    for scp in scp_list:
                        total = total + scp.quantity_requested
                    part_obj.requested_quantity = total
                    # print(f"TOTAL - {total}, qty - {part_obj.quantity}")
                    if int(total) < int(part_obj.quantity) or int(total) == int(part_obj.quantity):
                        part_obj.stock = "In Stock"
                    else:
                        part_obj.stock = "Need Stock"
                    part_obj.save()

            if comment:
                SpareContainerComments.objects.create(container=sparecontainer, comments=comment, created_user=request.user)

            SparePartsTracker.objects.create(sku_type="Container", activity="Created", time=datetime.now(), user=request.user)
            
            return Response({
                'status': True,
                'message': "Spare Container Created Successfully",
                'data': {'id': sparecontainer.id, 'container_name': sparecontainer.container_name}
            }, status=status.HTTP_201_CREATED)
        except Exception as e:
            return Response({
                'status': False,
                'message': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class ContainerDetailAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    container_serializer = NewSkuContainerSerializer

    def get(self, request, id):
        try:
            container = SpareContainer.objects.get(id=id)
            container_data = self.container_serializer(container).data

            part_sku_list = PartSKU.objects.filter(spare_container=None,
                                                       special_container=None,
                                                       part_sku_status="Available")
            special_parts_serializer = PartSKUSerializer(part_sku_list, many=True, fields=["part_sku_name", "id"])

            return Response({
                'status': True,
                'message': 'Data Fetched Successfully',
                'data': {
                    'container': container_data,
                    'special_parts_list': special_parts_serializer.data,
                }
            }, status=status.HTTP_200_OK)
        except SpareContainer.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Container not found'
            }, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id):
        try:
            data = request.data
            container = SpareContainer.objects.get(id=id)
            container_name = data.get("container_name")
            partsku = data.get("partsku", [])
            if isinstance(partsku, str):
                try:
                    partsku = json.loads(partsku)
                except (ValueError, TypeError, json.JSONDecodeError):
                    partsku = []

            if not container_name:
                return Response({'status': False, 'message': "Container name is required"}, status=status.HTTP_400_BAD_REQUEST)

            # --- Image/File Uploads ---
            try:
                if request.FILES:
                    container_files = request.FILES.getlist('container_files')
                else:
                    container_files = []
            except Exception:
                container_files = []

            # Handle direct file uploads
            if container_files:
                for file in container_files:
                    if file:
                        try:
                            image_key, _ = generate_s3_image_key(file, container.id, prefix="sparecontainer-files", generate_thumb=True)
                            SparePartFiles.objects.create(sparecontainer_id=container, images=image_key)
                        except Exception as e:
                            logger.error(f"Failed to save container file: {str(e)}")

            # --- PartSKU Management ---
            if partsku is not None:
                # Assuming partsku is a list of {'value': ID, ...} or just IDs
                try:
                    target_ids = [int(p['value'] if isinstance(p, dict) else p) for p in partsku]
                except (ValueError, TypeError):
                    target_ids = []

                updated_partsku = PartSKU.objects.filter(id__in=target_ids)
                part_id_list, part_sku_name_list = [], []

                # Assign new ones
                for part in updated_partsku:
                    if part.spare_container != container:
                        part_id_list.append(str(part.id))
                        part_sku_name_list.append(part.part_sku_name)
                        part.spare_container = container
                        part.part_sku_status = "In Use"
                        part.save()

                # Cleanup old ones
                left_partsku = PartSKU.objects.filter(spare_container=container).exclude(id__in=target_ids)
                left_part_id_list, left_part_skuname_list = [], []
                for left in left_partsku:
                    left_part_id_list.append(str(left.id))
                    left_part_skuname_list.append(left.part_sku_name)
                    left.spare_container = None
                    left.part_sku_status = "Available"
                    left.save()

                if left_part_id_list:
                    Logs(
                        log=f'| Spare_Container_{container.id} | User - {request.user} | Action - PartSKU Removed [{", ".join(left_part_id_list)}] | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                        event={"Container ID": container.id, "PartSKU IDs": left_part_id_list, "PartSKU Names": left_part_skuname_list},
                        item_id=f"CID_{container.id}"
                    ).save()
                if part_id_list:
                    Logs(
                        log=f'| Spare_Container_{container.id} | User - {request.user} | Action - PartSKU Added [{", ".join(part_id_list)}] | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                        event={"Container ID": container.id, "PartSKU IDs": part_id_list, "PartSKU Names": part_sku_name_list},
                        item_id=f"CID_{container.id}"
                    ).save()

            # --- Basic Fields ---
            container.container_name = container_name
            container.location = data.get('location', container.location)
            container.warehouse = data.get('warehouse', container.warehouse)
            container.part_number = data.get('part_number', container.part_number)

            # Comments normalization (strip <p> tags if present)
            comments = data.get('comments', container.comments)
            if comments and isinstance(comments, str):
                if comments.startswith('<p>') and comments.endswith('</p>'):
                    container.comments = comments[3:-4]
                else:
                    container.comments = comments
            else:
                container.comments = comments

            # --- Status Tracking ---
            old_status = container.status
            new_status = data.get('status', old_status)
            if old_status != new_status:
                statustime = ContainerStatusTimeTracking.objects.filter(spare_container=container).order_by('-id').first()
                in_time = 0
                if statustime:
                    in_time = ((timezone.now() - statustime.time).total_seconds() / 3600) / 24
                elif container.date_updated:
                    in_time = ((timezone.now() - container.date_updated).total_seconds() / 3600) / 24

                ContainerStatusTimeTracking.objects.create(spare_container=container, in_status_time=in_time, spare_part_status=old_status)

                # PORPI Tracker
                if new_status in ["Pending", "Pending with Issues"] and old_status not in ["Pending", "Pending with Issues"]:
                    SparePartsTracker.objects.create(sku_type="PORPI", activity=new_status, user=request.user)

                if new_status == "Closed":
                    container.date_closed = timezone.now()

            container.status = new_status
            rqty = data.get("quantity_requested", 0)
            container.quantity_requested = int(rqty) if str(rqty).isdigit() else None
            container.last_updated_by = request.user
            container.date_updated = timezone.now()
            container.save()

            # --- Linked Part Sync ---
            part_id = getattr(container, "part_id", None)
            if part_id:
                spare_part = SpareParts.objects.filter(id=part_id).first()
                if spare_part:
                    qty = data.get('quantity')
                    if qty is not None:
                        spare_part.quantity = int(qty) if str(qty).isdigit() else None
                        spare_part.save()

            # --- Finalize ---
            SparePartsTracker.objects.create(sku_type="Container", activity="Updated", user=request.user)
            Logs(
                log=f'| Spare_Container_{container.id} | User - {request.user} | Action - Container Updated | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={
                    "Container ID": container.id,
                    "Container Name": container.container_name,
                    "Status": container.status,
                    "Location": container.location
                },
                item_id=f"CID_{container.id}"
            ).save()

            return Response({
                'status': True,
                'message': 'Container Updated Successfully',
                'data': self.container_serializer(container).data
            }, status=status.HTTP_200_OK)
        except SpareContainer.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Container not found'
            }, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, id):
        try:
            container = SpareContainer.objects.get(id=id)

            # Clear all parts associations
            SpareContainerParts.objects.filter(container=container).delete()

            container.delete()

            Logs(
                log=f'{request.user} deleted spare Container with id {id} at {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={"id": id},
                item_id=f"CID_{id}"
            ).save()

            return Response({
                'status': True,
                'message': 'Container Deleted Successfully'
            }, status=status.HTTP_200_OK)
        except SpareContainer.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Container not found'
            }, status=status.HTTP_404_NOT_FOUND)

class ContainerPartsAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spare_container_edit_serializer = SpareContainerEditSerializer

    def get(self, request, id):
        try:
            container = SpareContainer.objects.get(id=id)

            parts_result = self.spare_container_edit_serializer(instance=container, context={'request': request})
            
            return Response({
                'status': True,
                'message': "Data Fetched Successfully",
                'data': {
                    'container_parts_list': parts_result.data.get('parts', []),
                }
            }, status=status.HTTP_200_OK)
        except SpareContainer.DoesNotExist:
            return Response({'status': False, 'message': "Container Not Found"}, status=status.HTTP_404_NOT_FOUND)

    def post(self, request, id):
        # Add part to container
        part_id = request.data.get('part_id')
        # template = request.data.get('template')
        qty = request.data.get('quantity', 0)
        qty_reqs = request.data.get('quantity_requested', 0)
        try:
            container = SpareContainer.objects.get(id=id)
            spare_part = SpareParts.objects.get(id=part_id)

            try:
                qty = int(qty)
                qty_reqs = int(qty_reqs)
            except (ValueError, TypeError):
                qty = 0
                qty_reqs = 0

            scp, created = SpareContainerParts.objects.get_or_create(
                container=container, part=spare_part, template=container.template,
                defaults={'quantity': qty, 'quantity_requested': qty_reqs}
            )
            if not created:
                if scp.quantity is None: scp.quantity = 0
                scp.quantity += int(qty)
                scp.save()

            return Response({'status': True, 'message': "Part Added to Container Successfully"}, status=status.HTTP_200_OK)
        except (SpareContainer.DoesNotExist, SpareParts.DoesNotExist):
            return Response({'status': False, 'message': "Container or Part Not Found"}, status=status.HTTP_404_NOT_FOUND)

class ContainerPartDetailAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spareparts_edit_serializer = SparePartsEditSerializer

    def get(self, request, id, part_id):
        try:
            scp = SpareContainerParts.objects.get(container_id=id, part_id=part_id)
            serializer = self.spareparts_edit_serializer(scp.part)
            part_data = {
                'part_id': scp.part.id,
                'part_name': scp.part.part_name,
                'quantity_requested': scp.quantity_requested,
                'status': scp.part.status,
                'sku': scp.part.sku
            }
            return Response({
                'status': True,
                'message': 'Data Fetched Successfully',
                'data': serializer.data
            }, status=status.HTTP_200_OK)
        except SpareContainerParts.DoesNotExist:
            return Response({'status': False, 'message': "Part not found in container"}, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id, part_id):
        # Update part quantity in container
        quantity = request.data.get('quantity')
        quantity_requested = request.data.get('quantity_requested')
        try:
            scp = SpareContainerParts.objects.get(container_id=id, part_id=part_id)
            part = scp.part
            container = scp.container

            if quantity is not None:
                try:
                    scp.quantity = int(quantity)
                except (ValueError, TypeError):
                    pass
            if quantity_requested is not None:
                try:
                    scp.quantity_requested = int(quantity_requested)
                except (ValueError, TypeError):
                    pass
            scp.save()

            # Metadata update for container
            container.date_updated = timezone.now()
            container.last_updated_by = request.user
            container.save()

            # Recalculate stock status for the part
            # Use part_name for grouping as per legacy logic
            scp_list = SpareContainerParts.objects.filter(part__part_name=part.part_name)
            total_requested = sum(item.quantity_requested or 0 for item in scp_list)

            part.requested_quantity = total_requested
            # Ensure part.quantity is treated as int for comparison
            actual_qty = part.quantity or 0
            if total_requested <= actual_qty:
                part.stock = "In Stock"
            else:
                part.stock = "Need Stock"
            part.save()

            # Logging and Tracking
            Logs(
                log=f'| Spare_Parts_Container_PID_{part.id} | User - {request.user} | Action - Part in container Edited | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={
                    "Part Name": part.part_name,
                    "Part ID": part.id,
                    "Quantity": quantity if quantity is not None else scp.quantity,
                    "Quantity Requested": quantity_requested if quantity_requested is not None else scp.quantity_requested,
                },
                item_id=f"PID_{part.id}"
            ).save()

            SparePartsTracker.objects.create(
                sku_type="Container",
                activity="Updated",
                time=timezone.now(),
                user=request.user
            )

            return Response({'status': True, 'message': "Quantity Updated Successfully", 'data': scp.id}, status=status.HTTP_200_OK)
        except SpareContainerParts.DoesNotExist:
            return Response({'status': False, 'message': "Part not found in container"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def delete(self, request, id, part_id):
        try:
            scp = SpareContainerParts.objects.get(container_id=id, part_id=part_id)
            scp.delete()
            return Response({'status': True, 'message': "Part removed from container successfully"}, status=status.HTTP_200_OK)
        except SpareContainerParts.DoesNotExist:
            return Response({'status': False, 'message': "Part not found in container"}, status=status.HTTP_404_NOT_FOUND)

class ContainerCommentsAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    container_comment_serializer = ContainerCommentSerializer

    def get(self, request, id):
        try:
            page = request.GET.get('page', 1)
            per_page = request.GET.get('per_page', 25)

            paginator = PageNumberPagination()
            paginator.page_size = int(per_page)

            comments = SpareContainerComments.objects.filter(container_id=id).order_by('-date_created')
            comments_page = paginator.paginate_queryset(comments, request)
            comments_result = self.container_comment_serializer(comments_page, many=True)

            return Response({
                'status': True,
                'message': "Container Comments Fetched Successfully",
                'data': {
                'comments': comments_result.data,
                'total_records': len(comments),
                'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                'next': paginator.get_next_link(),
                'previous': paginator.get_previous_link(),
                }
            }, status=status.HTTP_200_OK)
        except SpareContainerComments.DoesNotExist:
            return Response({'status': False, 'message': "Comments not found for container"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def post(self, request, id):
        try:
            comment_text = request.data.get('comment')
            if not comment_text:
                return Response({'status': False, 'message': "Comment text is required"}, status=status.HTTP_400_BAD_REQUEST)
            container = SpareContainer.objects.filter(id=id).first()
            if not container:
                return Response({
                    'data': {
                    'message': f'Container ({id}) does not exist.',
                    'status': False
                }}, status=status.HTTP_404_NOT_FOUND)

            container.comments = ""
            container.save()
            comment_obj = SpareContainerComments.objects.create(
                container=container,
                comments=comment_text,
                created_user=request.user,
                date_created=datetime.now()
            )
            Logs(
                log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | '
                    'Action - Container Comment Added | Date time - %s' % (
                        container.id,
                        request.user,
                        datetime.now(tz=tz).strftime(
                            '%I:%M:%S %p - %d %B %Y')),
                event={
                    "Container ID": container.id,
                    "Comments": comment_text,

                },item_id=f"CID_{container.id}"
            ).save()

            serializer = self.container_comment_serializer(comment_obj)
            return Response({
                'status': True,
                'message': "Comment Created Successfully",
                'data': serializer.data
            }, status=status.HTTP_201_CREATED)
        except SpareContainer.DoesNotExist:
            return Response({'status': False, 'message': "Container Not Found"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class ContainerCommentDetailAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    container_comment_serializer = ContainerCommentSerializer

    def get(self, request, id, comment_id):
        try:
            comment = SpareContainerComments.objects.get(id=comment_id, container_id=id)
            serializer = self.container_comment_serializer(comment)
            return Response({
                'status': True,
                'message': "Container comment fetched successfully",
                'data': serializer.data
            }, status=status.HTTP_200_OK)
        except SpareContainerComments.DoesNotExist:
            return Response({'status': False, 'message': "Comment Not Found"}, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id, comment_id):
        try:
            comment_obj = SpareContainerComments.objects.get(id=comment_id, container_id=id)
            if not comment_obj:
                return Response({'status': False, 'message': "Container comment not found"}, status=status.HTTP_404_NOT_FOUND)

            if comment_obj.created_user != request.user and not request.user.is_superuser:
                 return Response({'status': False, 'message': "Permission Denied"}, status=status.HTTP_403_FORBIDDEN)

            comment_text = request.data.get('comments')
            if not comment_text:
                return Response({'status': False, 'message': "Comment text is required"}, status=status.HTTP_400_BAD_REQUEST)

            comment_obj.comments = comment_text
            comment_obj.date_updated = timezone.now()
            comment_obj.save()

            Logs(
                log='| Spare_Parts_Container_Controller_Container_ID_%s | User - %s | Action - Comment History edited '
                    '| Date time - %s' % (
                        comment_obj.container.id,
                        request.user,
                        datetime.now(tz=tz).strftime(
                            '%I:%M:%S %p - %d %B %Y')),
                event={
                    "Container ID": comment_obj.container.id,
                    "Comments": comment_text,
                },item_id=f"CID_{comment_obj.container.id}"
            ).save()

            serializer = self.container_comment_serializer(comment_obj)
            return Response({
                'status': True,
                'message': "Container comment updated successfully",
                'data': serializer.data
            }, status=status.HTTP_200_OK)
        except SpareContainerComments.DoesNotExist:
            return Response({'status': False, 'message': "Comment Not Found"}, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, id, comment_id):
        try:
            comment = SpareContainerComments.objects.get(id=comment_id, container_id=id)
            if comment.created_user != request.user and not request.user.is_superuser:
                 return Response({'status': False, 'message': "Permission Denied"}, status=status.HTTP_403_FORBIDDEN)
            
            comment.delete()
            return Response({
                'status': True,
                'message': "Container comment deleted successfully"
            }, status=status.HTTP_200_OK)
        except SpareContainerComments.DoesNotExist:
            return Response({'status': False, 'message': "Comment Not Found"}, status=status.HTTP_404_NOT_FOUND)


class SparePartsAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    sparepart_serializer = SparePartsSerializer

    def get(self, request):
        exclude_template_id = request.GET.get('exclude_template_id')
        partlist = SpareParts.objects.filter(spare_type='SKU_PART').order_by('-id')
        if exclude_template_id:
            partlist = partlist.exclude(templates__id=exclude_template_id)

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page', 25)
        try:
            paginator.page_size = int(per_page)
        except (ValueError, TypeError):
            paginator.page_size = 25


        result_page = paginator.paginate_queryset(partlist, request)
        partlist_serializer = self.sparepart_serializer(instance=result_page, many=True)

        return Response({
            'status': True,
            'message': "Data Fetch Successfully",
            'data': {
                'part_list': partlist_serializer.data,
                'total_records': partlist.count(),
                'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                "next": paginator.get_next_link(),
                "previous": paginator.get_previous_link(),
            }
        }, status=status.HTTP_200_OK)

    def post(self, request):
        data = request.data
        # template_id = data.get("template_id", None)
        date = timezone.now()

        part_images = request.FILES.getlist('part_image') if request.FILES else []
        s3_keys = data.getlist("part_image") if hasattr(data, 'getlist') else data.get("part_image", [])
        if isinstance(s3_keys, str):
            try: s3_keys = json.loads(s3_keys)
            except: s3_keys = [s3_keys] if s3_keys else []

        part_length = data.get("part_length") or None
        part_height = data.get("part_height") or None
        part_width  = data.get("part_width") or None
        part_weight = data.get("part_weight") or None
        part_name   = data.get("part_name")
        quantity    = data.get("quantity") or None
        sku         = data.get("sku") or f"PART-{generate_part_id()}"
        part_status      = data.get("status") or None

        if not part_name:
            return Response({'status': False, 'message': "Part Name is required"}, status=status.HTTP_400_BAD_REQUEST)

        if sku and SpareParts.objects.filter(sku=sku).exists():
            return Response({'status': False, 'message': "Spare Part already exists with this SKU"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            spare_part = SpareParts.objects.create(
                part_name=part_name,
                user_created=request.user,
                date_created=date,
                spare_type="SKU_PART",
                part_length=part_length,
                part_width=part_width,
                part_height=part_height,
                part_weight=part_weight,
                quantity=quantity,
                # template_id=template_id,
                sku=sku,
                status=part_status,
                part_id=generate_part_id()
            )

            # Multiple Image Save ---------- uploaded files
            for image in part_images:
                image_key, _ = generate_s3_image_key(image, spare_part.id, prefix="sparepart-files", generate_thumb=True)
                PartsImages.objects.create(part=spare_part, part_image=image_key, user=request.user, date_created=date)

                Logs(
                    log=f'| Spare_Parts_PID_{spare_part.id} | User - {request.user} | Action - Part Image Added | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                    event={"Part Name": part_name, "Image Name": image.name, "Quantity": quantity, "SKU": sku},
                    item_id=f"PID_{spare_part.id}"
                ).save()

            # Multiple Image Save ---------- Presigned uploaded S3 keys
            for key in s3_keys:
                if isinstance(key, str) and key:
                    image_key = normalize_image_key(key)
                    PartsImages.objects.create(part=spare_part, part_image=image_key, user=request.user, date_created=date)
                    Logs(
                        log=f'| Spare_Parts_PID_{spare_part.id} | User - {request.user} | Action - Part Image Added | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                        event={"Part Name": part_name, "Image Name": image_key, "Quantity": quantity, "SKU": sku},item_id=f"PID_{spare_part.id}"
                    ).save()

            Logs(
                log=f'| Spare_Parts_PID_{spare_part.id} | User - {request.user} | Action - Part Created | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={"Part Name": part_name, "Part Length": part_length, "Part Width": part_width, "Part Weight": part_weight, "Quantity": quantity, "SKU": sku},
                item_id=f"PID_{spare_part.id}"
            ).save()

            return Response({
                'status': True,
                'message': 'Spare Part Created Successfully',
                'data': self.sparepart_serializer(instance=spare_part).data
            }, status=status.HTTP_201_CREATED)

        except Exception as e:
            return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

class SparePartDetailAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    spareparts_edit_serializer = SparePartsEditSerializer

    def get(self, request, id):
        try:
            spare_part = SpareParts.objects.get(id=id, spare_type='SKU_PART')
            serializer = self.spareparts_edit_serializer(instance=spare_part)
            return Response({
                'status': True,
                'message': 'Data Fetched Successfully',
                'data': serializer.data
            }, status=status.HTTP_200_OK)
        except SpareParts.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Spare Part not found'
            }, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id):
        try:
            spare_part = SpareParts.objects.get(id=id, spare_type='SKU_PART')

            if 'part_name' in request.data:
                spare_part.part_name = request.data['part_name']
            if 'status' in request.data:
                spare_part.status = request.data['status']
            if 'quantity' in request.data:
                spare_part.quantity = request.data['quantity']
            if 'part_length' in request.data:
                spare_part.part_length = request.data['part_length']
            if 'part_width' in request.data:
                spare_part.part_width = request.data['part_width']
            if 'part_height' in request.data:
                spare_part.part_height = request.data['part_height']
            if 'part_weight' in request.data:
                spare_part.part_weight = request.data['part_weight']

            spare_part.last_updated_by = request.user
            spare_part.date_updated = timezone.now()
            spare_part.save()

            Logs(
                log=f'| Spare_Parts_{spare_part.id} | User - {request.user} | Action - Part Updated | Date time - {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={"Part ID": spare_part.id, "Part Name": spare_part.part_name},
                item_id=f"PID_{spare_part.id}"
            ).save()
            
            return Response({
                'status': True,
                'message': 'Spare Part Updated Successfully',
                'data': self.spareparts_edit_serializer(instance=spare_part).data
            }, status=status.HTTP_200_OK)
        except SpareParts.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Spare Part not found'
            }, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, id):
        try:
            spare_part = SpareParts.objects.get(id=id, spare_type='SKU_PART')

            # Remove from all templates
            SpareTemplates.objects.filter(parts=spare_part).update(last_updated_by=request.user)
            templates = SpareTemplates.objects.filter(parts=spare_part)
            for template in templates:
                template.parts.remove(spare_part)

            # Remove from all containers
            SpareContainerParts.objects.filter(part=spare_part).delete()

            spare_part.delete()

            Logs(
                log=f'{request.user} deleted spare Part with id {id} at {datetime.now(tz=tz).strftime("%I:%M:%S %p - %d %B %Y")}',
                event={"id": id},
                item_id=f"PID_{id}"
            ).save()

            return Response({
                'status': True,
                'message': 'Spare Part Deleted Successfully'
            }, status=status.HTTP_200_OK)
        except SpareParts.DoesNotExist:
            return Response({
                'status': False,
                'message': 'Spare Part not found'
            }, status=status.HTTP_404_NOT_FOUND)


class RmaAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    rma_serializer = RmaPartsSerializer

    def get(self, request):
        rma_parts = NewRma.objects.all().order_by('date_issued').exclude(rma_status="Closed")

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page', 25)
        paginator.page_size = int(per_page)

        result_page = paginator.paginate_queryset(rma_parts, request)
        rma_data = self.rma_serializer(instance=result_page, many=True)

        return Response({
            'status': True,
            'message': "Data Fetched Successfully",
            'data': {
                'rma_list': rma_data.data,
                'total_records': rma_parts.count(),
                'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                "next": paginator.get_next_link(),
                "previous": paginator.get_previous_link(),
            }
        }, status=status.HTTP_200_OK)

    def post(self, request):
        rma_serializer = RmaSerializer(data=request.data)
        if rma_serializer.is_valid():
            rma_serializer.save(user_created=request.user)
            return Response({
                'status': True,
                'message': 'RMA Created Successfully',
                'data': rma_serializer.data
            }, status=status.HTTP_201_CREATED)
        return Response({
            'status': False,
            'message': rma_serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)

class RmaDetailAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)

    def get(self, request, id):
        try:
            rma = NewRma.objects.get(id=id)
            return Response({
                'status': True,
                'message': 'Data Fetched Successfully',
                'data': RmaSerializer(rma).data
            }, status=status.HTTP_200_OK)
        except NewRma.DoesNotExist:
            return Response({'status': False, 'message': 'RMA not found'}, status=status.HTTP_404_NOT_FOUND)

    def put(self, request, id):
        try:
            rma = NewRma.objects.get(id=id)
            rma_serializer = RmaSerializer(rma, data=request.data, partial=True)
            if rma_serializer.is_valid():
                rma_serializer.save(user_updated=request.user, date_updated=timezone.now())
                return Response({
                    'status': True,
                    'message': 'RMA Updated Successfully',
                    'data': rma_serializer.data
                }, status=status.HTTP_200_OK)
            return Response({'status': False, 'message': rma_serializer.errors}, status=status.HTTP_400_BAD_REQUEST)
        except NewRma.DoesNotExist:
            return Response({'status': False, 'message': 'RMA not found'}, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, id):
        try:
            rma = NewRma.objects.get(id=id)
            rma.delete()
            return Response({'status': True, 'message': 'RMA Deleted Successfully'}, status=status.HTTP_200_OK)
        except NewRma.DoesNotExist:
            return Response({'status': False, 'message': 'RMA not found'}, status=status.HTTP_404_NOT_FOUND)


class ProductsAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    product_serializer = ProductSerializer

    def get(self, request):
        exclude_templates = request.GET.get('exclude_templates', 'false').lower() == 'true'
        global_search = request.GET.get('global_search')

        product_query = Products.objects.values('sku', 'name').distinct().order_by('sku')

        if global_search:
            product_query = product_query.filter(
                Q(sku__icontains=global_search) | Q(name__icontains=global_search)
            )

        if exclude_templates:
            template_sku_list = SpareTemplates.objects.filter(product_name__isnull=False).values_list('product_name__sku', flat=True)
            product_query = product_query.exclude(sku__in=template_sku_list)

        paginator = PageNumberPagination()
        per_page = request.GET.get('per_page', 25)
        paginator.page_size = int(per_page)

        result_page = paginator.paginate_queryset(product_query, request)

        product_list = [{'sku': obj['sku'] or "None", 'name': obj['name'] or "None"} for obj in result_page] if result_page else []

        if not request.GET.get('page') or request.GET.get('page') == '1':
            product_list.insert(0, {'sku': '', 'name': '--'})

        return Response({
            'status': True,
            'message': "Data Fetched Successfully",
            'data': {
                'product_list': product_list,
                'total_records': product_query.count(),
                'page_count': str(paginator.page.paginator.num_pages) if paginator.page else "0",
                'next': paginator.get_next_link(),
                'previous': paginator.get_previous_link(),
            }
        }, status=status.HTTP_200_OK)

    def post(self, request):
        sku = request.data.get('sku')
        if sku and Products.objects.filter(sku=sku).exists():
            return Response({'status': False, 'message': 'Product with this SKU already exists'}, status=status.HTTP_400_BAD_REQUEST)

        product_serializer = self.product_serializer(data=request.data)
        if product_serializer.is_valid():
            product_serializer.save()
            return Response({
                'status': True,
                'message': 'Product Created Successfully',
                'data': product_serializer.data
            }, status=status.HTTP_201_CREATED)
        return Response({
            'status': False,
            'message': product_serializer.errors
        }, status=status.HTTP_400_BAD_REQUEST)

class ProductDetailAPIView(APIView):
    authentication_classes = (CustomTokenAuthentication,)
    permission_classes = (IsAuthenticated,)
    product_serializer = ProductSerializer

    def get(self, request, sku):
        try:
            # Products usually have SKU as a common identifier, but meta might use ID.
            # RmaAPIView used .values('sku', 'name') above.
            product = Products.objects.filter(sku=sku).first()
            if not product:
                return Response({'status': False, 'message': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
            return Response({
                'status': True,
                'message': 'Data Fetched Successfully',
                'data': self.product_serializer(product).data
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def put(self, request, sku):
        try:
            product = Products.objects.filter(sku=sku).first()
            if not product:
                return Response({'status': False, 'message': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
            new_sku = request.data.get('sku')
            if new_sku and new_sku != sku:
                if Products.objects.filter(sku=new_sku).exists():
                    return Response({'status': False, 'message': 'Product with this SKU already exists'}, status=status.HTTP_400_BAD_REQUEST)

            serializer = self.product_serializer(product, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return Response({
                    'status': True,
                    'message': 'Product Updated Successfully',
                    'data': serializer.data
                }, status=status.HTTP_200_OK)
            return Response({'status': False, 'message': serializer.errors}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    def delete(self, request, sku):
        try:
            product = Products.objects.filter(sku=sku).first()
            if not product:
                return Response({'status': False, 'message': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
            product.delete()
            return Response({'status': True, 'message': 'Product Deleted Successfully'}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({'status': False, 'message': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

