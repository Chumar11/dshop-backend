from django.db import models
from django.conf import settings

from dashboard.models import Products
from shipping.models import ShippingIdentifier
from django.contrib.auth import get_user_model
from dashboard.models import *
User = get_user_model()

class ProductSettings(models.Model):
    product_id = models.AutoField(primary_key=True, verbose_name='Product ID')
    inventory_id = models.BigIntegerField(unique=True, blank=True, null=True, verbose_name='Inventory ID')
    date_added = models.DateTimeField(blank=True, null=True, verbose_name='Date Added')
    approved = models.BooleanField(blank=True, null=True, verbose_name='Approved')
    is_active = models.BooleanField(blank=True, null=True, verbose_name='Active')
    sku = models.CharField(max_length=100, unique=True, blank=True, null=True, verbose_name='SKU')
    name = models.CharField(max_length=500, blank=True, null=True, verbose_name='Name')
    external_id = models.CharField(max_length=100, blank=True, null=True, verbose_name='External ID')
    external_name = models.CharField(max_length=500, blank=True, null=True, verbose_name='External Name')

    supplier = models.CharField(max_length=500, blank=True, null=True)

    set_cost_price = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True, verbose_name='Set Cost Price (CNY)')
    advertising_status = models.CharField(max_length=100, choices=(('current', 'Current'), ('processed', 'Processed')),
                                                            default='current', verbose_name='Advertising Status')
    advertising_comments = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Advertising Comments')
    advertising_date_processed = models.DateTimeField(blank=True, null=True, verbose_name='Advertising Date Processed')
    advertising_username = models.CharField(max_length=50, blank=True, null=True, verbose_name='Advertising Username')

    stock_processing_status = models.CharField(max_length=50, choices=(('unprocessed', 'Unprocessed'), ('processed', 'Processed')),
                                          default='unprocessed', verbose_name='Stock Processing Status')
    stock_processing_comments = models.CharField(max_length=1000, blank=True, null=True, verbose_name='Stock Processing Comments')
    stock_processing_date_processed = models.DateTimeField(blank=True, null=True, verbose_name='Stock Processing Date Processed')
    stock_processing_last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Stock Processing Last Updated')
    stock_processing_username = models.CharField(max_length=50, blank=True, null=True, verbose_name='Stock Processing Username')

    cost_to_pick = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True, verbose_name='Cost to Pick (AUD)')
    cost_to_process = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True, verbose_name='Cost to Process (AUD)')
    container_cost = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True, verbose_name='Container Cost (AUD)')
    advertising_cost = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True, verbose_name='Advertising Cost (Percentage)')
    shipping_identifier = models.ForeignKey(ShippingIdentifier,on_delete=models.CASCADE,null=True,blank=True)
    sale_status = models.CharField(max_length=500, blank=True, null=True)

    class Meta:
        verbose_name = 'Product Settings'
        verbose_name_plural = 'Products Settings'

    def __str__(self):
        return '%s, SKU: %s, Name: %s' % (self.inventory_id, self.sku, self.name)


class ProductSettingsTracker(models.Model):
    product_settings = models.ForeignKey(ProductSettings, null=True, blank=True, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    activity = models.CharField(max_length=100, null=False, blank=False)
    date_time = models.DateTimeField(blank=True, null=True)
    flag = models.CharField(max_length=50, null=True, blank=True)

    class Meta:
        verbose_name = 'Product Settings Tracker'
        verbose_name_plural = 'Product Settings Tracker'
        # managed = True

    def __str__(self):
        return '%s, SKU: %s, User: %s' % (self.product_settings.inventory_id, self.product_settings.sku,self.user.username)

class ProductKitting(models.Model):
    product = models.ForeignKey(ProductSettings,null=True,blank=True,on_delete=models.DO_NOTHING)
    name = models.CharField(max_length=500, blank=True, null=True)
    quantity = models.IntegerField(blank=True, null=True)
    sku = models.CharField(unique=False, max_length=100, blank=True, null=True)
    stock = models.IntegerField(blank=True, null=True)
    price = models.IntegerField(blank=True, null=True)
    sort = models.IntegerField(blank=True, null=True)


class productImages(models.Model):
    sku = models.CharField(max_length=100,null=False,blank=False)
    name = models.CharField(max_length=100, blank=True, null=True)
    image = models.CharField(max_length=500,null=True,blank=True)
    thumb_url = models.CharField(max_length=500, blank=True, null=True)
    medium_thumb_url = models.CharField(max_length=500, blank=True, null=True)
    timestamp = models.CharField(max_length=100,null=True,blank=True)

