from django.db import models
from django.conf import settings
from django.utils import timezone
from django.contrib.auth import get_user_model
from rma.models import NewRma
from dashboard.models import Products, ContainerTable

User = get_user_model()

STATUS = (
    ('Requested', 'Requested'),
    ('Pending', 'Pending'),
    ('Completed', 'Completed'),
    ('AwaitingParts', 'AwaitingParts'),
    ('Closed', 'Closed'),
)

STOCK = (
    ('In Stock', 'In Stock'),
    ('Need Stock', 'Need Stock')
)

WAREHOUSE = (
    ('brisbane', 'brisane'),
    ('Commerce Court', 'Commerce Court'),
    ('Huntington st', 'Huntington st'),
    ('Redcliffe Gardens', 'Redcliffe Gardens'),
    ('Grice-Yard', 'Grice-Yard'),
)


class SpareParts(models.Model):
    part_id = models.IntegerField(unique=True, null=True, blank=True)
    sku = models.CharField(max_length=100, unique=False, null=False, blank=False)
    part_name = models.CharField(max_length=100, blank=True, null=True)
    stock = models.CharField(max_length=20, choices=STOCK, default='In Stock')
    part_image = models.ImageField(blank=True, null=True)
    user_created = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    date_created = models.DateTimeField(blank=True, null=True)
    template_id = models.CharField(max_length=100, null=True, blank=True)
    product_name = models.OneToOneField(Products, null=True, blank=True, on_delete=models.CASCADE)
    parts = models.ManyToManyField("self")
    spare_type = models.CharField(max_length=20, null=True, blank=True)
    part_length = models.IntegerField(null=True, blank=True)
    part_width = models.IntegerField(null=True, blank=True)
    part_height = models.IntegerField(null=True, blank=True)
    part_weight = models.FloatField(null=True, blank=True)
    quantity = models.IntegerField(null=True, blank=True)
    requested_quantity = models.IntegerField(null=True, blank=True)
    date_updated = models.DateTimeField(auto_now=True)
    last_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='last_updated_parts', blank=True,
                                        null=True)
    # adding a status field to accept values from front end as "processed" or "unprocessed"(VUEJ-1612)
    status = models.CharField(max_length=30, null=True, blank=True)

class SpareTemplates(models.Model):
    template_id = models.IntegerField(unique=True, null=True, blank=True)
    sku = models.CharField(max_length=100, unique=False, null=False, blank=False)
    template_name = models.CharField(max_length=100, blank=True, null=True)
    product_name = models.OneToOneField(Products, null=True, blank=True, on_delete=models.CASCADE)
    parts = models.ManyToManyField(SpareParts, related_name='templates')
    user_created = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    date_created = models.DateTimeField(blank=True, null=True)
    date_updated = models.DateTimeField(auto_now=True)
    last_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='last_updated_templates', blank=True, null=True)
    status = models.CharField(max_length=30, null=True, blank=True)

    def __str__(self):
        return self.sku

class SpareTemplateInstructions(models.Model):
    template = models.ForeignKey(SpareTemplates, on_delete=models.CASCADE, null=True, blank=True)
    template_instructions = models.FileField(blank=True, null=True)
    user_uploaded = models.ForeignKey(User, on_delete=models.CASCADE, blank=True, null=True)
    date_uploaded = models.DateTimeField(auto_now=True, blank=True, null=True)

    def __str__(self):
        return str(self.user_uploaded) if self.user_uploaded else "Instruction"

class SpareContainer(models.Model):
    status = models.CharField(max_length=50, choices=STATUS, default='Requested')
    container_name = models.CharField(max_length=100, null=True, blank=True)
    comments = models.TextField(blank=True, null=True)
    quantity_requested = models.IntegerField(null=True, blank=True)
    location = models.CharField(max_length=100, null=True, blank=True)
    date_updated = models.DateTimeField(auto_now=True)
    date_created = models.DateTimeField(blank=True, null=True)
    date_resolved = models.DateTimeField(blank=True, null=True)
    date_closed = models.DateTimeField(blank=True, null=True)
    created_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    last_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='last_updated', blank=True,
                                        null=True)
    template = models.ForeignKey(SpareTemplates, on_delete=models.CASCADE, null=True, blank=True)
    rma = models.ForeignKey(NewRma, null=True, blank=True, on_delete=models.CASCADE)
    part_number = models.CharField(max_length=100, null=True, blank=True)
    warehouse = models.CharField(max_length=100, choices=WAREHOUSE, default='Brisbane')

    def get_comment(self, comment):
        comment_list = SpareContainerComments.objects.filter(container=self, comments__icontains=comment).count()
        print(comment_list)
        if comment_list > 0:
            return True
        else:
            return False

class SpareContainerParts(models.Model):
    part = models.ForeignKey(SpareParts, on_delete=models.CASCADE, related_name='template_part')
    container = models.ForeignKey(SpareContainer, on_delete=models.CASCADE, null=True, blank=True)
    template = models.ForeignKey(SpareTemplates, on_delete=models.CASCADE, null=True, blank=True)
    quantity = models.IntegerField(null=True, blank=True)
    quantity_requested = models.IntegerField(null=True, blank=True)
    date_created = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)


class SparePartsTracker(models.Model):
    sku_type = models.CharField(max_length=20, null=True, blank=True)
    activity = models.CharField(max_length=40, null=True, blank=True)
    time = models.DateTimeField(null=False, blank=False, default=timezone.now)
    user = models.ForeignKey(User, on_delete=models.DO_NOTHING, related_name="parts_user")


class PartsImages(models.Model):
    part = models.ForeignKey(SpareParts, on_delete=models.CASCADE, related_name='part_for_image')
    part_image = models.ImageField(blank=True, null=True, max_length=255)
    user = models.ForeignKey(User, on_delete=models.DO_NOTHING, related_name="parts_image_user")
    date_created = models.DateTimeField(null=False, blank=False, default=timezone.now)


class SpareContainerComments(models.Model):
    comments = models.TextField(blank=True, null=True)
    date_created = models.DateTimeField(null=False, blank=False, default=timezone.now)
    container = models.ForeignKey(SpareContainer, on_delete=models.CASCADE, null=True, blank=True)
    created_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, related_name="comment_created_user")
    date_updated = models.DateTimeField(null=True, blank=True)


class SpecialSpareContainer(models.Model):
    container_name = models.CharField(max_length=100, null=True, blank=True)
    status = models.CharField(max_length=100, choices=STATUS, default='Requested')
    part = models.CharField(max_length=15000, null=True, blank=True)
    comments = models.TextField(blank=True, null=True)
    location = models.CharField(max_length=100, null=True, blank=True)
    date_updated = models.DateTimeField(auto_now=True)
    date_created = models.DateTimeField(blank=True, null=True)
    date_resolved = models.DateTimeField(blank=True, null=True)
    date_closed = models.DateTimeField(blank=True, null=True)
    part_number = models.CharField(max_length=100, null=True, blank=True)
    template = models.CharField(max_length=100, null=True, blank=True)
    created_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    last_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='Special_last_updated', blank=True,
                                        null=True)
    rma = models.ForeignKey(NewRma, null=True, blank=True, on_delete=models.CASCADE)
    scid = models.CharField(max_length=20, null=False, blank=False, unique=True)
    warehouse = models.CharField(max_length=100, choices=WAREHOUSE, default='Brisbane')

    # quantity_requested = models.IntegerField(null=True, blank=True)
    # quantity = models.IntegerField(null=True, blank=True)

    def get_comment(self, comment):
        comment_list = SpecialSpareContainerComments.objects.filter(container=self, comments__icontains=comment).count()
        if comment_list > 0:
            return True
        else:
            return False


class SpecialSpareContainerComments(models.Model):
    comments = models.TextField(blank=True, null=True)
    date_created = models.DateTimeField(null=False, blank=False, default=timezone.now)
    container = models.ForeignKey(SpecialSpareContainer, on_delete=models.CASCADE)
    created_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, related_name="spare_comment_created_user")
    date_updated = models.DateTimeField(null=True, blank=True)

class SparePartSettings(models.Model):
    status = models.CharField(max_length=5000)
    warehouse = models.CharField(max_length=5000, default="Brisbane")


PART_SKU_STATUS = (
    ('In Use', 'In Use'),
    ('Available', 'Available')
)


class PartSKU(models.Model):
    part_sku_name = models.CharField(max_length=20000, null=True, blank=True)
    part_sku_status = models.CharField(choices=PART_SKU_STATUS, default="Available",
                                       max_length=200, null=True, blank=True)
    spare_container = models.ForeignKey(SpareContainer, on_delete=models.SET_NULL, related_name="sparecontainers",
                                        null=True, blank=True)
    special_container = models.ForeignKey(SpecialSpareContainer, on_delete=models.SET_NULL,
                                          related_name="specialcontainers", null=True, blank=True)
    date_updated = models.DateTimeField(null=True, blank=True, auto_now=True)

    def __str__(self):
        return self.part_sku_name


class SpareContainerReport(models.Model):
    sku = models.CharField(max_length=100, unique=False, null=False, blank=False)
    part_name = models.CharField(max_length=100, blank=True, null=True)
    total_count = models.IntegerField(null=True, blank=True)
    closed_count = models.IntegerField(null=True, blank=True)
    completed_count = models.IntegerField(null=True, blank=True)
    sku_type = models.CharField(max_length=50,null=True, blank=True)

    def __str__(self):
        return self.sku


SPARE_PART_STATUS = (
    ("Processed", "Processed"),
    ("Unprocessed", "Unprocessed")
)


# class ContainerSparePart(models.Model):
#     part_id = models.IntegerField(null=True, blank=True)
#     sku = models.CharField(max_length=100, null=False, blank=False)
#     container = models.ForeignKey(ContainerTable, on_delete=models.CASCADE, verbose_name='Container ID')
#     part_name = models.CharField(max_length=100, blank=True, null=True)
#     user_created = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="user_created")
#     processed_user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,related_name="processed_user")
#     spare_part = models.ForeignKey(SpareParts, null=True, blank=True, on_delete=models.SET_NULL)
#     spare_part_status = models.CharField(choices=SPARE_PART_STATUS,default="Unprocessed",max_length=100, null=True, blank=True)
#     quantity = models.IntegerField(null=True, blank=True)
#     date_processed = models.DateTimeField(null=True, blank=True)

#     def __str__(self):
#         return self.sku


class SparePartTrendReport(models.Model):
    time = models.DateTimeField(null=True, blank=True, auto_now_add=True)
    spare_part_status = models.CharField(null=True, blank=True,max_length=240)
    spare_container_count = models.IntegerField(null=True, blank=True)
    special_container_count = models.IntegerField(null=True, blank=True)


class ContainerStatusTimeTracking(models.Model):
    spare_part_status = models.CharField(null=True, blank=True, max_length=240)
    in_status_time = models.FloatField(null=True, blank=True)
    time = models.DateTimeField(null=True, blank=True, auto_now_add=True)
    spare_container = models.ForeignKey(SpareContainer,null=True, blank=True, on_delete=models.SET_NULL)
    special_container = models.ForeignKey(SpecialSpareContainer, null=True, blank=True, on_delete=models.SET_NULL)

    def __str__(self):
        return self.spare_part_status


class SKUPartsReleaseSettings(models.Model):
    spare_part_release_status = models.CharField(null=True, blank=True, max_length=2000)
    days_to_release = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return self.spare_part_release_status

class SparePartReportData(models.Model):
    part_id = models.IntegerField(unique=True)
    sku = models.CharField(null=True,blank=True,max_length=240)
    part_sku = models.CharField(null=True,blank=True,max_length=240)
    product_name = models.CharField(null=True,blank=True,max_length=240)
    part_name = models.CharField(null=True,blank=True,max_length=240)
    qty_req = models.CharField(null=True,blank=True,max_length=240)
    incoming = models.FloatField(null=True,blank=True)
    current_qty_requested = models.FloatField(null=True,blank=True)
    total_qty_requested = models.CharField(null=True, blank=True, max_length=240)

# < Spare container edit image/video upload modifications || SR || VUEJ-1255>
class SparePartFiles(models.Model):
    sparecontainer_id = models.ForeignKey(SpareContainer,on_delete=models.CASCADE)
    images = models.FileField(upload_to='spare-files', null=True, blank=True, max_length=500)

class SpareContainerFiles(models.Model):
    sparecontainer_id = models.ForeignKey(SpecialSpareContainer, on_delete=models.CASCADE)
    images = models.FileField(upload_to='spare-container-file', null=True, blank=True, max_length=500)
