from django.contrib import admin
from spare_parts.models import  *

# Register your models here.

admin.site.register(SpareParts)
admin.site.register(SpareContainer)
admin.site.register(SpareContainerParts)
admin.site.register(SparePartsTracker)
admin.site.register(PartsImages)
admin.site.register(SpareContainerComments)
admin.site.register(SpecialSpareContainer)
admin.site.register(SpecialSpareContainerComments)
admin.site.register(SpareTemplateInstructions)
admin.site.register(SparePartSettings)
admin.site.register(PartSKU)
admin.site.register(SpareTemplates)
admin.site.register(SpareContainerReport)
# admin.site.register(ContainerSparePart)
admin.site.register(SparePartTrendReport)
admin.site.register(ContainerStatusTimeTracking)
admin.site.register(SKUPartsReleaseSettings)
admin.site.register(SparePartReportData)
admin.site.register(SparePartFiles)
admin.site.register(SpareContainerFiles)
