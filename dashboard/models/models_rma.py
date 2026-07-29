from django.db import models


class Rma(models.Model):
    rma_id = models.BigIntegerField(unique=True, blank=True, null=True)
    order_id = models.CharField(max_length=100, blank=True, null=True)   
    invoice_number = models.CharField(max_length=100, blank=True, null=True)   
    customer_username = models.CharField(max_length=50, blank=True, null=True)    
    staff_username = models.CharField(max_length=50, blank=True, null=True)    
    purchase_order_number = models.CharField(max_length=50, blank=True, null=True)    
    internal_notes = models.TextField(blank=True, null=True)  
    currency_code = models.CharField(max_length=50, blank=True, null=True)   
    rma_status = models.CharField(max_length=500, blank=True, null=True)
    shipping_refund_amount = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)  
    shipping_refund_taxCode = models.CharField(max_length=50, blank=True, null=True)  
    surcharge_refund_amount = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)   
    refund_subtotal = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)   
    refund_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)   
    refund_tax_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)   
    tax_inclusive = models.BooleanField(blank=True, null=True)
    date_issued = models.DateTimeField(blank=True, null=True)
    date_updated = models.DateTimeField(blank=True, null=True)   
    date_approved = models.DateTimeField(blank=True, null=True)
    refunded_total = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    timestamp = models.DateTimeField(auto_now_add=True,null=True, blank=True)
    closed_timestamp = models.DateTimeField(blank=True,null=True)
    closed_user = models.CharField(max_length=50,null=True,blank=True)
    item_return_condition = models.CharField(blank=True,null=True,max_length=100)
    resolved_timestamp = models.DateTimeField(blank=True,null=True)
    resolved_user = models.CharField(blank=True,null=True,max_length=50)
    rma_outcome = models.CharField(blank=True,null=True,max_length=100)
    rma_reason = models.CharField(blank=True,null=True,max_length=100)
    ticket_number = models.CharField(blank=True,unique=False,null=True,max_length=50)

    def get_rma_products(self):
        product_list = RmaLines.objects.filter(order_id=self.order_id)
        if product_list.count() != 0:
            return product_list
        return None

    class Meta:
        verbose_name_plural = 'RMA'

    def __str__(self):
        return self.order_id


class RmaLines(models.Model):
    rma_line_id = models.CharField(max_length=100, unique=True, blank=True, null=True)
    order_id = models.CharField(max_length=100, blank=True, null=True)
    sku = models.CharField(max_length=100, blank=True, null=True)      
    quantity = models.IntegerField(blank=True, null=True)       
    product_name = models.CharField(max_length=200, blank=True, null=True)         
    item_notes = models.TextField(blank=True, null=True)      
    item_number = models.CharField(max_length=100, blank=True, null=True)       
    extra = models.CharField(max_length=100, blank=True, null=True)      
    refund_subtotal = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)        
    tax = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)         
    tax_code = models.CharField(max_length=50, blank=True, null=True)        
    warehouse_id = models.IntegerField(blank=True, null=True)     
    warehouse_name = models.CharField(max_length=100, blank=True, null=True)         
    warehouse_reference = models.CharField(max_length=100, blank=True, null=True)        
    resolution_outcome = models.CharField(max_length=100, blank=True, null=True)      
    return_reason = models.CharField(max_length=1000, blank=True, null=True)  
    item_status_type = models.CharField(max_length=100, blank=True, null=True)      
    item_status = models.CharField(max_length=100, blank=True, null=True)       
    resolution_status = models.CharField(max_length=100, blank=True, null=True)      
    manufacturer_claims = models.CharField(max_length=100, blank=True, null=True)
    is_restock_issued = models.BooleanField(blank=True, null=True)
    order_line_id = models.CharField(max_length=100, blank=True,null=True)
    order_line_qty = models.IntegerField(blank=True,null=True)

    class Meta:
        verbose_name = 'RmaLine'
        verbose_name_plural = 'RmaLines'

    def __str__(self):
        return 'RmaLine ID: %s' % self.rma_line_id
   

class Refunds(models.Model):
    refund_id = models.BigIntegerField(blank=True, unique=True, null=True)
    order_id = models.CharField(max_length=100, blank=True, null=True)
    refund_amount = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)    
    payment_method_id = models.BigIntegerField(blank=True, null=True)       
    payment_method_name = models.CharField(max_length=100, blank=True, null=True)       
    date_issued = models.DateTimeField(blank=True, null=True)      
    date_refunded = models.DateTimeField(blank=True, null=True)       
    refund_status = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        verbose_name = 'Refund'
        verbose_name_plural = 'Refunds'

    def __str__(self):
        return 'Refund ID: %s' % self.refund_id
