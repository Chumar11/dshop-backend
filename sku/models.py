from django.db import models
from dashboard.models import Products

# Create your models here.

STATUS = (
    ('Requested', 'Requested'),
    ('Pending', 'Pending'),
    ('Completed', 'Completed'),
    ('AwaitingParts', 'AwaitingParts'),
    ('Closed', 'Closed')
)


class SkuContainer(models.Model):
    product = models.OneToOneField(Products, on_delete=models.CASCADE)
    container_name = models.CharField(max_length=100, null=True, blank=True)
    date_created = models.DateTimeField(blank=True, null=True)
    staff_user = models.CharField(max_length=20, blank=True, null=True)


class SkuParts(models.Model):
    sku = models.CharField(max_length=32, unique=True, blank=True, null=True, verbose_name='SKU')
    part_name = models.CharField(max_length=100, blank=True, null=True)
    price = models.FloatField(blank=True, null=True)
    images = models.ImageField(blank=True, null=True)
    comments = models.TextField(blank=True, null=True)
    user_created = models.CharField(max_length=50, blank=True, null=True)
    date_created = models.DateTimeField(blank=True, null=True)
    container = models.ManyToManyField(SkuContainer)
    date_updated = models.DateTimeField(blank=True, null=True)
    template_name = models.CharField(max_length=100, null=True, blank=True)
    product_name = models.OneToOneField(Products,null=True,blank=True, on_delete=models.CASCADE)
    parts = models.ManyToManyField("self")
    staff_username = models.CharField(max_length=32, blank=True, null=True)
    sku_type = models.CharField(max_length=20, null=True, blank=True)


class SkuContainerStatus(models.Model):
    sku_parts = models.ForeignKey(SkuParts, on_delete=models.CASCADE)
    status = models.CharField(max_length=20, choices=STATUS, default='Requested')
    date_resolved = models.DateTimeField(blank=True, null=True)
    date_closed = models.DateTimeField(blank=True, null=True)
    location = models.CharField(max_length=50)
    quantity_requested = models.IntegerField(default=0)