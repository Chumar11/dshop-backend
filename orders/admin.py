from django.contrib import admin
from orders.models import *

# Register your models here.

admin.site.register(OrderList)
admin.site.register(OrdersBackup)
admin.site.register(OrderLineBackup)
admin.site.register(ExtraOptionsBackup)
admin.site.register(StickyNotesBackup)
admin.site.register(OrderPaymentBackup)
