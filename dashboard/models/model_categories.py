from django.db import models

class Categories(models.Model):
    id = models.AutoField(primary_key=True, unique=True, verbose_name='Category ID')
    category_id = models.IntegerField(blank=True, null=True)
    category_name = models.CharField(max_length=500, blank=True, null=True)
    parent_category_id = models.IntegerField(blank=True, null=True)
    active = models.BooleanField(blank=True, null=True)
    sort_order = models.CharField(max_length=100, blank=True, null=True)
    on_site_map = models.BooleanField(blank=True, null=True)
    on_menu = models.BooleanField(blank=True, null=True)
    allow_reviews = models.BooleanField(blank=True, null=True)
    require_login = models.CharField(max_length=100, blank=True, null=True)
    category_reference = models.CharField(max_length=500, blank=True, null=True)
    short_description_1 = models.CharField(max_length=500, blank=True, null=True)
    short_description_2 = models.CharField(max_length=500, blank=True, null=True)
    short_description_3 = models.CharField(max_length=500, blank=True, null=True)
    description_1 = models.TextField(blank=True, null=True)
    description_2 = models.TextField(blank=True, null=True)
    description_3 = models.TextField(blank=True, null=True)
    external_source = models.CharField(max_length=500, blank=True, null=True)
    external_reference_1 = models.CharField(max_length=500, blank=True, null=True)
    external_reference_2 = models.CharField(max_length=500, blank=True, null=True)
    external_reference_3 = models.CharField(max_length=500, blank=True, null=True)
    date_posted = models.DateTimeField(blank=True, null=True)
    date_updated = models.DateTimeField(blank=True, null=True)



class Categorymessages(models.Model):
    id = models.IntegerField(primary_key=True)
    order_id = models.IntegerField(blank=True, null=True)
    message = models.TextField(blank=True, null=True)
    severity_code = models.CharField(max_length=500, blank=True, null=True)
    description = models.TextField(blank=True, null=True)




class Categoryrelatedcontents(models.Model):
    id = models.IntegerField(primary_key=True)
    order_id = models.IntegerField(blank=True, null=True)
    content_id = models.IntegerField(blank=True, null=True)
