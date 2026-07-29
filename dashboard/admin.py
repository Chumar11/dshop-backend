from django.contrib import admin
from dashboard.models import *

# Register your models here.

# model_categories
admin.site.register(Categories)
admin.site.register(Categorymessages)
admin.site.register(Categoryrelatedcontents)

# model_containers
admin.site.register(ContainerTable)
admin.site.register(ContainerUploadFiles)
admin.site.register(ContainerSettingsModel)

# model_logs
admin.site.register(Logs)

# model_orders
admin.site.register(consignmentdetails)
# admin.site.register(eBay)
admin.site.register(ExtraOptions)
admin.site.register(Orders)
admin.site.register(OrderLine)
admin.site.register(OrderPayment)
admin.site.register(StickyNotes)

# model_products
admin.site.register(CrossSellProducts)
admin.site.register(FreeGifts)
admin.site.register(Images)
admin.site.register(ItemSpecifics)
admin.site.register(KitComponents)
admin.site.register(RelatedContents)
admin.site.register(SalesChannels)
admin.site.register(UpsellProducts)
admin.site.register(Products)
admin.site.register(ProductCategories)
admin.site.register(ProductMessages)
admin.site.register(ProductWarning)
admin.site.register(PriceGroups)
admin.site.register(WarehouseQuantity)
admin.site.register(WarehouseLocations)

# model_product_settings
admin.site.register(productImages)
admin.site.register(ProductKitting)
admin.site.register(ProductSettings)
admin.site.register(ProductSettingsTracker)

# model_rms
admin.site.register(Rma)
admin.site.register(RmaLines)
admin.site.register(Refunds)
