from django.contrib import messages
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views import View
from dashboard.models import Products, Rma
from .forms import CreateSkuForm, SkuFilterForm, CreatePartForm, CreateSkuContainer
from .models import SkuParts, SkuContainer
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from .serializers import *
from rest_framework.permissions import IsAuthenticated
from accounts.authentication import CustomTokenAuthentication

import logging

logger = logging.getLogger('debug')

# ~~~ SKU MAIN FILTER page ~~~ #
class SkuListView(View):
    def get(self, request):
        try:
            form = SkuFilterForm(request.POST)
            return render(request, 'sku_list.html', {'form': form})
        except Exception as e:
            print(f'Exception at GET method - SkuListView - {e}')
            logger.debug(f'Exception at GET method - SkuListView - {e}')

    def post(self, request):
        try:
            data = request.POST
            form = SkuFilterForm(request.POST)
            sku_type = request.POST.get('sku_type')
            date_type = request.POST.get('date_type')
            start_date = request.POST.get('start_date')
            end_date = request.POST.get('end_date')
            sku = request.POST.get('sku')
            rma_number = request.POST.get('rma_number')
            content = ''
            validated_dict = {}
            for key in data:
                if data[key] != "":
                    validated_dict[key] = data[key]

            filters = {
                key: value
                for key, value in validated_dict.items()
                if key in ['staff_username']
            }
            date_filter = {}
            rma_content = ''
            rma_table = False

            # if RMA Number is entered in the filter, Data should fetched from RMA table
            # with rma_outcome equals "Moved to Parts"
            # ~~~~~~~~~~~~~~~~~~~~~~~~~     FILTER    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
            if rma_number:
                rma_table = True
                if date_type:
                    if date_type == "date_created": #different in two tables
                        date_type = "date_issued"
                rma_details = Rma.objects.filter(rma_id=rma_number).filter(rma_outcome="Moved to Parts")
                if start_date and end_date and date_type:
                    date_filter[f"{date_type}__date__range"] = [start_date, end_date]
                    rma_content = rma_details.filter(**date_filter)
                else:
                    rma_content = rma_details
            else:
                print('\n No RMA Entered\n')
            # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
            # SKU type can have three values such as [SKU template,container and parts]
            # ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
            if sku_type == 'sku_container':
                content_query = SkuContainer.objects.filter(**filters)
                if start_date and end_date and date_type:
                    date_filter[f"{date_type}__date__range"] = [start_date, end_date]
                    content = content_query.filter(**date_filter)
                else:
                    content = content_query
            elif sku_type == 'sku_template':
                filters['sku_type'] = 'SKU_TEMPLATE'
                content_query = SkuParts.objects.filter(**filters)
                if start_date and end_date and date_type:
                    date_filter[f"{date_type}__date__range"] = [start_date, end_date]
                    content = content_query.filter(**date_filter)
                else:
                    content = content_query
            else:
                sku_type = "" if rma_number else "sku_part"
                filters['sku_type'] = 'SKU_PART'
                if sku:
                    filters['sku'] = sku
                else:
                    filters = filters
                content_query = SkuParts.objects.filter(**filters)
                if start_date and end_date and date_type:
                    date_filter[f"{date_type}__date__range"] = [start_date, end_date]
                    content = content_query.filter(**date_filter)
                else:
                    content = content_query
            return render(request, 'sku_list.html',
                          {'form': form, 'content': content, 'type': sku_type, 'rma_table': rma_table,
                           'rma_content': rma_content})
        except Exception as e:
            logger.debug(f'Exception at POST method - SkuListView - {e}')
            return redirect('sku:sku-list')

# ~~~ SKU page redirect on ADD button ~~~ #
class NewSkuView(View):
    def post(self, request):
        try:
            content = request.POST.get('sku_type')
            if content == 'sku_template':
                return redirect("sku:create-sku-template")
            elif content == 'sku_container':
                return redirect("sku:create-sku-container")
            elif content == 'sku_part':
                return redirect('sku:create-sku-part')
        except Exception as e:
            logger.debug(f'Exception at GET method - NewSkuView - {e}')
            return redirect('sku:sku-list')

# ~~~ create new SKU Template ~~~ #
class CreateSkuTemplateView(View):
    def get(self, request):
        try:
            form = CreateSkuForm(request.POST)
            pfulllist = Products.objects.all()
            part_list = SkuParts.objects.all()
            return render(request, 'create_skutemplate.html',
                          {'form': form, 'pfulllist': pfulllist, 'partList': part_list})
        except Exception as e:
            logger.debug(f'Exception at GET method - CreateSkuTemplate -{e}')
            return redirect('sku:sku-list')

    def post(self, request):
        try:
            # ----------------- values passed ------------------------
            template_name = request.POST.get('sku_template_name')
            product_name = request.POST.get('product')
            parts_list = request.POST.getlist('part')
            containers = request.POST.getlist('container')
            # -----------------------------------------
            product_instance = Products.objects.filter(sku=product_name).first()
            date = timezone.now()
            skutemplate = SkuParts.objects.create(template_name=template_name, product_name=product_instance,
                                                  date_created=date, staff_username=request.user.username,
                                                  sku_type="SKU_TEMPLATE")
            for part in parts_list:
                product_part = SkuParts.objects.filter(sku=part).first()
                if product_part:
                    skutemplate.parts.add(product_part)
            for container in containers:
                container_obj = SkuContainer.objects.filter(id=container).first()
                if container_obj:
                    skutemplate.container.add(container_obj)
            messages.success(request, "Template Created Successfully")
            return redirect('sku:sku-list')
        except Exception as e:
            logger.debug(f'Exception at POST method - CreateSkuTemplateView -{e}')
            return redirect('sku:sku-list')

# ~~~ create new SKU container ~~~ #
class CreateSkuContainerView(View):
    def get(self, request):
        try:
            form = CreateSkuContainer(request.POST)
            return render(request, 'create_skucontainer.html', {'form': form})
        except Exception as e:
            logger.debug(f'Exception at CreateSkuContainer -{e}')

    def post(self, request):
        try:
            product_sku = request.POST.get('product')
            name = request.POST.get('container_name')
            product = Products.objects.filter(sku=product_sku).first()
            date = timezone.now()
            SkuContainer.objects.create(container_name=name, product=product, date_created=date,
                                        staff_user=request.user.username)
            messages.success(request, "Container Created Successfully")
            return redirect('sku:sku-list')
        except Exception as e:
            logger.debug(f'Exception occured at CreateSkuContainer - {e}')
            return redirect('sku:sku-list')

# ~~~ create new SKU part ~~~ #
class CreateSkuPartView(View):
    def get(self, request):
        try:
            form = CreatePartForm(request.POST)
            return render(request, 'create_skupart.html', {'form': form})
        except Exception as e:
            logger.debug(f'Exception occured at - CreateSkuParts -{e}')
            return redirect('sku:sku-list')

    def post(self, request):
        try:
            part_name = request.POST.get('part_name')
            price = request.POST.get('price')
            images = request.FILES.get('part_images')
            comments = request.POST.get('comments')
            container = request.POST.getlist('container')
            parts = request.POST.getlist('part')

            date = timezone.now()
            skupart = SkuParts.objects.create(part_name=part_name, price=price, images=images, comments=comments,
                                              user_created=request.user.username, date_created=date,
                                              sku_type="SKU_PART")

            print(f'part - {skupart}')
            print(f'Continaer - {container}\n')
            print(f'Parts - {parts}\n')
            if container and container[0] != '':
                for cont in container:
                    containertemplate = SkuContainer.objects.filter(id=cont).first()
                    skupart.container.add(containertemplate)
                    sku_id = "C" + str(cont) + "-P" + str(skupart.id)
                    skupart.sku = sku_id

            if parts:
                for part in parts:
                    parts_part = SkuParts.objects.filter(id=part).first()
                    skupart.parts.add(parts_part)
                    sku_id = "P" + str(part) + "-P" + str(skupart.id)
                    skupart.sku = sku_id

            skupart.save()
            messages.success(request, "Part Created Successfully")
            return redirect('sku:sku-list')
        except Exception as e:
            logger.debug(f'Exception occured at CreateSkuPart - {e}')
            return redirect('sku:sku-list')
