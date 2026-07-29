from django.contrib import admin
from .models import *
# from django.urls import path, include
# from .forms import SuburbMappingForm
# from .views import SuburbMappingImportView


# class AdminSuburbMapping(admin.ModelAdmin):
# 	form = SuburbMappingForm
# 	change_list_template = "shipping_templates/admin_changelist.html"
#
# 	def get_urls(self):
# 		urls = super(AdminSuburbMapping, self).get_urls()
# 		my_urls = [
# 			# path('import-csv/', self.admin_site.admin_view(SuburbMappingImportView.as_view()),
# 				 name="import-csv"),
# 			# path('export-csv/', self.export_csv),
# 		]
# 		return my_urls + urls

# Register your models here.
admin.site.register(PostCode)
admin.site.register(PostageZone)
admin.site.register(SuburbMapping)
admin.site.register(WeightRange)
admin.site.register(CarrierRates)
admin.site.register(ShippingOptions)
admin.site.register(ShippingIdentifier)
