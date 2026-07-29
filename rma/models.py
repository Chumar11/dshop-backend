from django.db import models
from django.conf import settings

# Create your models here.

class NewRma(models.Model):
    rma_id = models.IntegerField(unique=True, blank=True, null=True)
    cage_number = models.IntegerField(blank=True, null=True)
    order_id = models.CharField(max_length=32, blank=True, null=True)
    external_id = models.CharField(max_length=32, blank=True, null=True)
    product_name = models.CharField(max_length=320, blank=True, null=True)
    invoice_number = models.CharField(max_length=32, blank=True, null=True)
    customer_username = models.CharField(max_length=32, blank=True, null=True)
    staff_username = models.CharField(max_length=32, blank=True, null=True)
    purchase_order_number = models.CharField(max_length=32, blank=True, null=True)
    internal_notes = models.TextField(blank=True, null=True)
    currency_code = models.CharField(max_length=32, blank=True, null=True)
    rma_status = models.CharField(max_length=500, blank=True, null=True)
    shipping_refund_amount = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_refund_taxCode = models.CharField(max_length=32, blank=True, null=True)
    surcharge_refund_amount = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    refund_subtotal = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    refund_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    refund_gift_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    refund_tax_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    tax_inclusive = models.BooleanField(blank=True, null=True)
    date_issued = models.DateTimeField(blank=True, null=True)
    date_updated = models.DateTimeField(blank=True, null=True)
    user_updated = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="RMA_Updated")
    date_approved = models.DateTimeField(blank=True, null=True)
    refunded_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    return_postage_cost = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    timestamp = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    ticket_number = models.CharField(blank=True, unique=False, null=True, max_length=32)
    resolved_timestamp = models.DateTimeField(blank=True, null=True)
    resolved_user = models.CharField(blank=True, null=True, max_length=32)
    closed_timestamp = models.DateTimeField(blank=True, null=True)
    user_created = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    closed_user = models.CharField(max_length=32, null=True, blank=True)
    approved_by_user = models.CharField(max_length=32, null=True, blank=True)
    item_return_condition = models.CharField(blank=True, null=True, max_length=100)
    rma_outcome = models.CharField(blank=True, null=True, max_length=100)
    rma_reason = models.CharField(blank=True, null=True, max_length=100)
    warehouse_comments = models.TextField(blank=True, null=True)
    office_comments = models.TextField(blank=True, null=True)
    cust_support_comments = models.TextField(blank=True, null=True)
    processing_time = models.CharField(blank=True, null=True, max_length=100)
    processing_start = models.DateTimeField(blank=True, null=True)
    processing_end = models.DateTimeField(blank=True, null=True)
    trading_cases = models.CharField(max_length=5000, null=True, blank=True)
    warehouse = models.CharField(max_length=5000, null=True, blank=True)


    # def get_rma_products(self):
    #     product_list = RmaLines.objects.filter(order_id=self.order_id)
    #     if product_list.count() != 0:
    #         return product_list
    #     return None

    def __str__(self):
        return str(self.rma_id)
