from django.db import models
from django.conf import settings
from shipping.models import ShippingIdentifier, CarrierRates


class SalesChannels(models.Model):
    inventory_id = models.BigIntegerField()
    sku = models.CharField(max_length=32)
    sales_channel_id = models.IntegerField(blank=True, null=True)
    sales_channel_name = models.CharField(max_length=500, blank=True, null=True)
    is_approved = models.BooleanField(blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Sales Channels'

    def __unicode__(self):
        return self.sales_channel_name


class Images(models.Model):
    inventory_id = models.BigIntegerField()
    sku = models.CharField(max_length=32)
    name = models.CharField(max_length=500, blank=True, null=True)
    url = models.CharField(max_length=500, blank=True, null=True)
    thumb_url = models.CharField(max_length=500, blank=True, null=True)
    medium_thumb_url = models.CharField(max_length=500, blank=True, null=True)
    timestamp = models.CharField(max_length=100, blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Images'

    def __str__(self):
        return self.name


class FreeGifts(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    free_gift_sku = models.CharField(max_length=32)

    class Meta:
        verbose_name_plural = 'Free Gifts'

    def __str__(self):
        return self.sku


class CrossSellProducts(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    cross_sell_product_sku = models.CharField(max_length=32)

    class Meta:
        verbose_name_plural = 'Cross Sell Products'

    def __str__(self):
        return self.sku


class UpsellProducts(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    upsell_product_sku = models.CharField(max_length=32)

    class Meta:
        verbose_name_plural = 'Upsell Products'

    def __str__(self):
        return self.sku


class KitComponents(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    component_sku = models.CharField(max_length=500, blank=True, null=True)
    component_value = models.CharField(max_length=500, blank=True, null=True)
    assemble_quantity = models.IntegerField(blank=True, null=True)
    minimum_quantity = models.IntegerField(blank=True, null=True)
    maximum_quantity = models.IntegerField(blank=True, null=True)
    sort_order = models.IntegerField(blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Kit Components'

    def __str__(self):
        return self.component_sku


class PriceGroups(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    group_id = models.CharField(max_length=500, blank=True, null=True)
    group = models.CharField(max_length=500, blank=True, null=True)
    price = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    promotion_price = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    minimum_quantity = models.IntegerField(blank=True, null=True)
    maximum_quantity = models.IntegerField(blank=True, null=True)
    multiple = models.IntegerField(blank=True, null=True)
    multiple_start_quantity = models.IntegerField(blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Price Groups'

    def __str__(self):
        return self.group_id


class ProductCategories(models.Model):
    inventory_id = models.BigIntegerField()
    sku = models.CharField(max_length=50)
    category_id = models.IntegerField(blank=True, null=True)
    priority = models.IntegerField(blank=True, null=True)
    category_name = models.CharField(max_length=500, blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Categories'
        unique_together = ('sku', 'category_id')

    def __str__(self):
        return self.category_name


class ItemSpecifics(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    name = models.CharField(max_length=500, blank=True, null=True)
    value = models.CharField(max_length=500, blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Item Specifics'

    def __str__(self):
        return self.name


class WarehouseQuantity(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    warehouse_id = models.IntegerField(blank=True, null=True)
    quantity = models.IntegerField(blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Warehouse Quantity'
        unique_together = ('inventory_id', 'sku', 'warehouse_id')

    def __str__(self):
        return str(self.warehouse_id)


class WarehouseLocations(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    location_id = models.CharField(max_length=500, blank=True, null=True)
    warehouse_id = models.CharField(max_length=500, blank=True, null=True)
    type = models.CharField(max_length=500, blank=True, null=True)
    priority = models.IntegerField(blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Warehouse Locations'

    def __str__(self):
        return self.location_id


class RelatedContents(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    content_id = models.IntegerField(blank=True, null=True)
    content_name = models.CharField(max_length=500, blank=True, null=True)
    content_type_id = models.IntegerField(blank=True, null=True)
    content_type_name = models.CharField(max_length=500, blank=True, null=True)
    priority = models.IntegerField(blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Related Contents'

    def __str__(self):
        return str(self.content_id)


class ProductMessages(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    message = models.TextField(blank=True, null=True)
    severity_code = models.CharField(max_length=500, blank=True, null=True)
    description = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Messages'

    def __str__(self):
        return self.message


class ProductWarning(models.Model):
    inventory_id = models.IntegerField()
    sku = models.CharField(max_length=32)
    message = models.TextField(blank=True, null=True)
    severity_code = models.CharField(max_length=500, blank=True, null=True)

    class Meta:
        verbose_name = 'Warning'
        verbose_name_plural = 'Warnings'

    def __str__(self):
        return self.message


class Products(models.Model):
    product_id = models.AutoField(primary_key=True, verbose_name='Product ID')
    sku = models.CharField(max_length=100, unique=True, blank=True, null=True, verbose_name='SKU')
    name = models.CharField(max_length=500, blank=True, null=True, verbose_name='Name')
    inventory_id = models.BigIntegerField(unique=True, blank=True, null=True)
    parent_sku = models.CharField(max_length=100, blank=True, null=True)
    product_type = models.CharField(max_length=500, blank=True, null=True)
    accounting_code = models.CharField(max_length=100, blank=True, null=True)
    virtual = models.BooleanField(blank=True, null=True)
    brand = models.CharField(max_length=500, blank=True, null=True)
    model = models.CharField(max_length=500, blank=True, null=True)
    category_names = models.TextField(blank=True, null=True)
    sort_order_1 = models.IntegerField(blank=True, null=True)
    sort_order_2 = models.IntegerField(blank=True, null=True)
    rrp = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    default_price = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    promotion_price = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    promotion_start_date = models.DateTimeField(blank=True, null=True)
    promotion_start_date_local = models.DateTimeField(blank=True, null=True)
    promotion_start_date_utc = models.DateTimeField(blank=True, null=True)
    promotion_expiry_date = models.DateTimeField(blank=True, null=True)
    promotion_expiry_date_local = models.DateTimeField(blank=True, null=True)
    promotion_expiry_date_utc = models.DateTimeField(blank=True, null=True)
    date_arrival = models.DateTimeField(blank=True, null=True)
    date_arrival_utc = models.DateTimeField(blank=True, null=True)
    cost_price = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    unit_of_measure = models.CharField(max_length=500, blank=True, null=True)
    base_unit_of_measure = models.CharField(max_length=500, blank=True, null=True)
    base_unit_per_quantity = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    buy_unit_quantity = models.IntegerField(blank=True, null=True)
    quantity_per_scan = models.IntegerField(blank=True, null=True)
    sell_unit_quantity = models.IntegerField(blank=True, null=True)
    pre_order_quantity = models.IntegerField(blank=True, null=True)
    pick_priority = models.CharField(max_length=500, blank=True, null=True)
    pick_zone = models.CharField(max_length=500, blank=True, null=True)
    approved = models.BooleanField(blank=True, null=True)
    is_active = models.BooleanField(blank=True, null=True)
    is_neto_utility = models.BooleanField(blank=True, null=True)
    is_gift_voucher = models.BooleanField(blank=True, null=True)
    visible = models.BooleanField(blank=True, null=True)
    tax_free_item = models.BooleanField(blank=True, null=True)
    tax_inclusive = models.BooleanField(blank=True, null=True)
    approved_for_pos = models.BooleanField(blank=True, null=True)
    approved_for_mobile_store = models.BooleanField(blank=True, null=True)
    search_keywords = models.CharField(max_length=1000, blank=True, null=True)
    short_description = models.TextField(blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    terms_and_conditions = models.TextField(blank=True, null=True)
    features = models.TextField(blank=True, null=True)
    specifications = models.TextField(blank=True, null=True)
    warranty = models.TextField(blank=True, null=True)
    artist_or_author = models.CharField(max_length=500, blank=True, null=True)
    format = models.CharField(max_length=500, blank=True, null=True)
    model_number = models.CharField(max_length=500, blank=True, null=True)
    subtitle = models.CharField(max_length=1000, blank=True, null=True)
    availability_description = models.TextField(blank=True, null=True)
    sales_channels =  models.ForeignKey(SalesChannels, on_delete=models.CASCADE, blank=True, null=True)
    images = models.ForeignKey(Images, on_delete=models.CASCADE, blank=True, null=True)
    image_url = models.CharField(max_length=500, blank=True, null=True)
    brochure_url = models.CharField(max_length=500, blank=True, null=True)
    product_url = models.CharField(max_length=500, blank=True, null=True)
    date_added = models.DateTimeField(blank=True, null=True)
    date_added_local = models.DateTimeField(blank=True, null=True)
    date_added_utc = models.DateTimeField(blank=True, null=True)
    date_updated = models.DateTimeField(blank=True, null=True)
    date_updated_local = models.DateTimeField(blank=True, null=True)
    date_updated_utc = models.DateTimeField(blank=True, null=True)
    upc = models.CharField(max_length=500, blank=True, null=True)
    upc_1 = models.CharField(max_length=500, blank=True, null=True)
    upc_2 = models.CharField(max_length=500, blank=True, null=True)
    upc_3 = models.CharField(max_length=500, blank=True, null=True)
    type = models.CharField(max_length=500, blank=True, null=True)
    sub_type = models.CharField(max_length=500, blank=True, null=True)
    numbers_of_labels_to_print = models.IntegerField(blank=True, null=True)
    reference_number = models.IntegerField(blank=True, null=True)
    internal_notes = models.TextField(blank=True, null=True)
    barcode_height = models.IntegerField(blank=True, null=True)
    is_inventoried = models.CharField(max_length=100, blank=True, null=True)
    is_bought = models.CharField(max_length=100, blank=True, null=True)
    is_sold = models.CharField(max_length=100, blank=True, null=True)
    expense_account = models.CharField(max_length=500, blank=True, null=True)
    purchase_tax_code = models.CharField(max_length=500, blank=True, null=True)
    cost_of_sales_account = models.CharField(max_length=500, blank=True, null=True)
    income_account = models.CharField(max_length=100, blank=True, null=True)
    asset_account = models.CharField(max_length=100, blank=True, null=True)
    item_height = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    item_length = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    item_width = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_height = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_length = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_width = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    shipping_weight = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    cubic_weight = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    handling_time = models.DateTimeField(blank=True, null=True)
    supplier_item_code = models.CharField(max_length=500, blank=True, null=True)
    split_for_warehouse_picking = models.CharField(max_length=500, blank=True, null=True)
    ebay_description = models.TextField(blank=True, null=True)
    primary_supplier = models.CharField(max_length=500, blank=True, null=True)
    display_template = models.CharField(max_length=500, blank=True, null=True)
    editable_kit_bundle = models.BooleanField(blank=True, null=True)
    requires_packaging = models.BooleanField(blank=True, null=True)
    seo_page_title = models.CharField(max_length=500, blank=True, null=True)
    seo_meta_keywords = models.CharField(max_length=1000, blank=True, null=True)
    seo_page_heading = models.CharField(max_length=500, blank=True, null=True)
    seo_meta_description = models.TextField(blank=True, null=True)
    seo_canonical_url = models.TextField(blank=True, null=True)
    is_asset = models.BooleanField(blank=True, null=True)
    when_to_repeat_on_standing_orders = models.CharField(max_length=500, blank=True, null=True)
    serial_tracking = models.BooleanField(blank=True, null=True)
    group = models.CharField(max_length=500, blank=True, null=True)
    shipping_category = models.CharField(max_length=500, blank=True, null=True)
    job = models.CharField(max_length=500, blank=True, null=True)
    monthly_spend_requirement = models.DecimalField(max_digits=100, decimal_places=2, blank=True, null=True)
    restricted_to_user_group = models.CharField(max_length=500, blank=True, null=True)
    item_url = models.TextField(blank=True, null=True)
    automatic_url = models.TextField(blank=True, null=True)
    committed_quantity = models.IntegerField(blank=True, null=True)
    available_sell_quantity = models.IntegerField(blank=True, null=True)
    free_gifts = models.ForeignKey(FreeGifts, on_delete=models.CASCADE, blank=True, null=True)
    cross_sell_products = models.ForeignKey(CrossSellProducts, on_delete=models.CASCADE, blank=True, null=True)
    upsell_products = models.ForeignKey(UpsellProducts, on_delete=models.CASCADE, blank=True, null=True)
    kit_components = models.ForeignKey(KitComponents, on_delete=models.CASCADE, blank=True, null=True)
    price_groups = models.ForeignKey(PriceGroups, on_delete=models.CASCADE, blank=True, null=True)
    categories = models.ForeignKey(ProductCategories, on_delete=models.CASCADE, blank=True, null=True)
    item_specifics = models.ForeignKey(ItemSpecifics, on_delete=models.CASCADE, blank=True, null=True)
    warehouse_quantity = models.ForeignKey(WarehouseQuantity, on_delete=models.CASCADE, blank=True, null=True)
    warehouse_locations = models.ForeignKey(WarehouseLocations, on_delete=models.CASCADE, blank=True, null=True)
    related_contents = models.ForeignKey(RelatedContents, on_delete=models.CASCADE, blank=True, null=True)
    messages = models.ForeignKey(ProductMessages, on_delete=models.CASCADE, blank=True, null=True)
    warning = models.ForeignKey(ProductWarning, on_delete=models.CASCADE, blank=True, null=True)
    shipping_identifier = models.ForeignKey(ShippingIdentifier, on_delete=models.CASCADE,blank=True,null=True)

    google_shopping = models.CharField(max_length=100, blank=True, null=True)
    google_categories = models.CharField(max_length=500, blank=True, null=True)

    class Meta:
        verbose_name = 'Product'
        verbose_name_plural = 'Products'

    def __str__(self):
        return '%s, SKU: %s, Name: %s' % (self.inventory_id, self.sku, self.name)

    def save(self, *args, **kwargs):
        ship_if = ShippingIdentifier.objects.create(name=self.name + "_identifier")
        carriers = CarrierRates.objects.values_list("id", flat=True)
        ship_if.carrier_rates.add(*carriers)
        self.shipping_identifier = ship_if
        super(Products, self).save(*args, **kwargs)
