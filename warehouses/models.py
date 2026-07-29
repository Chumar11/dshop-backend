from django.db import models

class Warehouse(models.Model):
    warehouse_name = models.CharField(max_length=100, default="Brisbane", unique=True, blank=True, null=True)
    def __str__(self):
        return self.warehouse_name
