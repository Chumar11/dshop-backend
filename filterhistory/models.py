from django.db import models

# Create your models here.
class FilterHistory(models.Model):
    user_id = models.CharField(max_length=100)
    table_name = models.CharField(max_length=100)
    page_size = models.IntegerField()
    columns_order = models.JSONField()
    created_date = models.DateField(auto_now=True)
