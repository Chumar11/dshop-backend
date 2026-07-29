from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver

import orders
from orders.models import OrderList


class ExtraOptions(models.Model):
    order_id = models.CharField(max_length=100, blank=True, null=True)
    name = models.CharField(max_length=500, blank=True, null=True)
    value = models.CharField(max_length=50, blank=True, null=True)

    class Meta:
        verbose_name = 'Extra Options'
        verbose_name_plural = 'Extra Options'
        indexes = [
            models.Index(fields=['order_id'])
        ]

    def __str__(self):
        return self.order_id


class eBay(models.Model):
    order_id = models.CharField(max_length=100, blank=True, null=True)
    ebay_username = models.CharField(max_length=32, blank=True, null=True)
    ebay_store_name = models.CharField(max_length=32, blank=True, null=True)
    ebay_auction_id = models.CharField(max_length=32, blank=True, null=True)
    ebay_transaction_id = models.CharField(max_length=100, blank=True, null=True)
    listing_type = models.CharField(max_length=32, blank=True, null=True)
    date_created = models.DateTimeField(blank=True, null=True)
    date_paid = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name_plural = 'eBay'
        indexes = [
            models.Index(fields=['order_id'])
        ]

    def __str__(self):
        return self.order_id


class OrderPayment(models.Model):
    order_id = models.CharField(max_length=100, blank=True, null=True)
    order_payment_id = models.CharField(max_length=100, blank=True, null=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    payment_type = models.CharField(max_length=50, blank=True, null=True)
    date_paid = models.DateTimeField(blank=True, null=True)

    class Meta:
        verbose_name = 'Order Payment'
        verbose_name_plural = 'Order Payments'
        indexes = [
            models.Index(fields=['order_id'])
        ]

    def __str__(self):
        return self.order_id


class StickyNotes(models.Model):
    order_id = models.CharField(max_length=100, blank=True, null=True)
    sticky_note_id = models.IntegerField(blank=True, null=True)
    title = models.CharField(max_length=50, blank=True, null=True)
    description = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = 'Sticky Note'
        verbose_name_plural = 'Sticky Notes'
        indexes = [
            models.Index(fields=['order_id'])
        ]

    def __str__(self):
        return self.order_id


class OrderLine(models.Model):
    order_id = models.CharField(max_length=100, blank=True, null=True)
    quantity = models.IntegerField(blank=True, null=True)
    sku = models.CharField(max_length=100, blank=True, null=True)
    order_line_id = models.CharField(max_length=100, blank=True, null=True)
    product_name = models.CharField(max_length=500, blank=True, null=True)
    item_notes = models.TextField(blank=True, null=True)
    serial_number = models.CharField(max_length=500, blank=True, null=True)
    pick_quantity = models.IntegerField(blank=True, null=True)
    backorder_quantity = models.IntegerField(blank=True, null=True)
    unit_price = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    tax = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    tax_code = models.CharField(max_length=500, blank=True, null=True)
    warehouse_id = models.CharField(max_length=100, blank=True, null=True)
    warehouse_name = models.CharField(max_length=500, blank=True, null=True)
    warehouse_reference = models.CharField(max_length=100, blank=True, null=True)
    percent_discount = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    product_discount = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    cost_price = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_method = models.CharField(max_length=500, blank=True, null=True)
    shipping_tracking = models.CharField(max_length=500, blank=True, null=True)
    shipping = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    weight = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    cubic = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    article = models.CharField(max_length=100, blank=True, null=True)
    length = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    width = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    height = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    transist_cover = models.CharField(max_length=100, blank=True, null=True)
    notes = models.CharField(max_length=500, blank=True, null=True)
    extra = models.CharField(max_length=500, blank=True, null=True)
    bin_loc = models.CharField(max_length=500, blank=True, null=True)
    quantity_shipped = models.IntegerField(blank=True, null=True)
    coupon_discount = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    external_system_identifier = models.CharField(max_length=100, blank=True, null=True)
    external_order_reference = models.CharField(max_length=100, blank=True, null=True)
    external_order_line_reference = models.CharField(max_length=100, blank=True, null=True)
    extra_options = models.ForeignKey(ExtraOptions, on_delete=models.CASCADE, blank=True, null=True)
    ebay = models.ForeignKey(eBay, on_delete=models.CASCADE, blank=True, null=True)

    class Meta:
        verbose_name = 'Order Line'
        verbose_name_plural = 'Order Lines'
        indexes = [
            models.Index(fields=['order_id', 'order_line_id'])
        ]

    def __str__(self):
        return self.order_id


class Orders(models.Model):
    order_id = models.CharField(max_length=500, blank=True, null=True, unique=True)
    shipping_option = models.CharField(max_length=500, blank=True, null=True)
    delivery_instruction = models.TextField(blank=True, null=True)
    related_order_id = models.CharField(max_length=500, blank=True, null=True)
    grand_total = models.DecimalField(max_digits=32, decimal_places=2, blank=True, null=True)
    client_ip_address = models.CharField(max_length=500, blank=True, null=True)
    tax_inclusive = models.BooleanField(blank=True, null=True)
    order_tax = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    surcharge_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    surcharge_taxable = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_tax = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_discount = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    date_required = models.DateTimeField(blank=True, null=True)
    date_invoiced = models.DateField(blank=True, null=True)
    date_paid = models.DateTimeField(blank=True, null=True)
    date_placed = models.DateTimeField(blank=True, null=True)
    date_updated = models.DateTimeField(blank=True, null=True)
    shipping_signature = models.BooleanField(blank=True, null=True)
    realtime_confirmation = models.CharField(max_length=500, blank=True, null=True)
    internal_order_notes = models.TextField(blank=True, null=True)
    username = models.CharField(max_length=500, blank=True, null=True)
    order_status = models.CharField(max_length=500, blank=True, null=True)
    order_type = models.CharField(max_length=500, blank=True, null=True)
    on_hold_type = models.CharField(max_length=500, blank=True, null=True)
    email = models.CharField(max_length=500, blank=True, null=True)
    sales_person = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_1 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_2 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_3 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_4 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_5 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_6 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_7 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_8 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_9 = models.CharField(max_length=500, blank=True, null=True)
    customer_ref_10 = models.CharField(max_length=500, blank=True, null=True)
    sales_channel = models.CharField(max_length=500, blank=True, null=True)
    ship_first_name = models.CharField(max_length=500, blank=True, null=True)
    ship_last_name = models.CharField(max_length=500, blank=True, null=True)
    ship_company = models.CharField(max_length=500, blank=True, null=True)
    ship_street_line_1 = models.CharField(max_length=500, blank=True, null=True)
    ship_street_line_2 = models.CharField(max_length=500, blank=True, null=True)
    ship_city = models.CharField(max_length=500, blank=True, null=True)
    ship_country = models.CharField(max_length=500, blank=True, null=True)
    ship_state = models.CharField(max_length=500, blank=True, null=True)
    ship_post_code = models.CharField(max_length=500, blank=True, null=True)
    ship_phone = models.CharField(max_length=500, blank=True, null=True)
    ship_fax = models.CharField(max_length=500, blank=True, null=True)
    bill_first_name = models.CharField(max_length=500, blank=True, null=True)
    bill_last_name = models.CharField(max_length=500, blank=True, null=True)
    bill_company = models.CharField(max_length=500, blank=True, null=True)
    bill_street_line_1 = models.CharField(max_length=500, blank=True, null=True)
    bill_street_line_2 = models.CharField(max_length=500, blank=True, null=True)
    bill_city = models.CharField(max_length=500, blank=True, null=True)
    bill_country = models.CharField(max_length=100, blank=True, null=True)
    bill_state = models.CharField(max_length=100, blank=True, null=True)
    bill_post_code = models.CharField(max_length=100, blank=True, null=True)
    bill_phone = models.CharField(max_length=100, blank=True, null=True)
    bill_fax = models.CharField(max_length=100, blank=True, null=True)
    product_subtotal = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    purchase_order_number = models.CharField(max_length=500, blank=True, null=True)
    coupon_code = models.CharField(max_length=500, blank=True, null=True)
    coupon_discount = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    complete_status = models.CharField(max_length=500, blank=True, null=True)
    order_line = models.ForeignKey('OrderLine', on_delete=models.SET_NULL, blank=True, null=True)
    # order_line = models.ForeignKey(OrderLine, on_delete=models.CASCADE, blank=True, null=True)
    order_payment = models.ForeignKey(OrderPayment, on_delete=models.CASCADE, blank=True, null=True)
    sticky_note = models.ForeignKey(StickyNotes, on_delete=models.CASCADE, blank=True, null=True)
    email_send = models.BooleanField(default=False)
    dispatched_on = models.DateTimeField(blank=True, null=True)
    feedback_mail_sent = models.BooleanField(default=False, null=True, blank=True)

    class Meta:
        verbose_name = 'Order'
        verbose_name_plural = 'Orders'
        indexes = [
            models.Index(fields=['order_id'])
        ]

    def __str__(self):
        if self.email:
            return self.order_id + "-" + self.email
        else:
            return self.order_id

class consignmentdetails(models.Model):
    order_id = models.CharField(max_length=100, blank=False)
    article = models.CharField(max_length=100, blank=True)
    length = models.CharField(max_length=100, blank=True)
    width = models.CharField(max_length=100, blank=True)
    height = models.CharField(max_length=100, blank=True)
    weight = models.CharField(max_length=100, blank=True)
    cubic = models.CharField(max_length=100, blank=True)
    transist_cover = models.CharField(max_length=100, blank=True)


@receiver(post_save, sender=Orders)
def create_order_list_entry(sender, instance, created, **kwargs):
    if created:
        print("Instance", instance.order_id)
        OrderList.objects.create(order_id=instance.order_id, store=instance.sales_channel)
