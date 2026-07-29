from django.db import models
from django.utils import timezone

class PostCode(models.Model):
    """
    contains all postcodes
    """
    code = models.IntegerField()

    class Meta:
        verbose_name = 'Postcodes'
        verbose_name_plural = 'Postcodes'

    def __str__(self):
        return str(self.code)

class CarrierRates(models.Model):
    """
    here the rules for the shipping price are added by the user.
    It also allows users to add the aggregated zones to add price
    and weight brackets for the zones
    """
    id = models.AutoField(primary_key=True, unique=True)
    name = models.CharField(max_length=100)
    status = models.BooleanField()
    fuel_levy = models.FloatField()
    fuel_levy_amount = models.FloatField()
    package_allowance = models.FloatField()
    package_allowance_amount = models.FloatField()
    cubic_factor = models.IntegerField()
    initial_price = models.IntegerField()
    cost_per_kg = models.FloatField()
    cost_per_parcel = models.FloatField()
    description = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = 'Carrier Rates'
        verbose_name_plural = 'Carrier Rates'

    def __str__(self):
        return self.name

class ShippingIdentifier(models.Model):
    name = models.CharField(max_length=1000)
    carrier_rates = models.ManyToManyField(CarrierRates, blank=True)

class PostageZone(models.Model):
    """
    Allows postcodes to be grouped into zones by creating “Zone Groups”
    """
    postcode = models.ForeignKey(PostCode,on_delete= models.CASCADE,blank=True,null=True)
    postcode_start = models.IntegerField(blank=True,null=True)
    postcode_finish = models.IntegerField(blank=True,null=True)
    zone = models.CharField(max_length=100)
    country = models.CharField(max_length=100)
    carrier_rates = models.ForeignKey(CarrierRates, on_delete=models.CASCADE,blank=True,null=True)

    class Meta:
        verbose_name = 'Postage Zone'
        verbose_name_plural = 'Postage Zone'

    def __str__(self):
        return  '%s' % (self.zone)

    def save(self, *args, **kwargs):
            super(PostageZone, self).save(*args, **kwargs)

class WeightRange(models.Model):
    """
    defines weight range, shipping option can send
    """

    min_weight = models.IntegerField()
    max_weight = models.IntegerField()
    zone = models.ManyToManyField(PostageZone)

    class Meta:
        verbose_name = 'Weight Ranges'
        verbose_name_plural = 'Weight Ranges'

    def __str__(self):
        return '%s-%s' % (self.min_weight, self.max_weight)

class ShippingOptions(models.Model):
    """
     where the display and calculation settings are kept
    """
    TYPE_CHOICES = (
        ('e', 'Express'),
        ('s', 'Standard'),
    )
    name = models.CharField(max_length=100)
    status = models.BooleanField()
    description = models.TextField(blank=True, null=True)
    routing_group = models.CharField(max_length=200)
    visible_to_customer = models.BooleanField(default=True)
    visible_to_staff = models.BooleanField(default=True)
    deliver_to_po_box = models.BooleanField(default=True)
    delievery_type = models.CharField(max_length=1, choices=TYPE_CHOICES)
    can_combine = models.BooleanField(default=True)
    max_length = models.IntegerField()
    weight_range = models.ForeignKey(WeightRange, on_delete=models.CASCADE)

    class Meta:
        verbose_name = 'Shipping Options'
        verbose_name_plural = 'Shipping Options'

    def __str__(self):
        return self.name

class SuburbMapping(models.Model):
    """
    Allows users to map a postcode to a suburb.
    """
    name = models.CharField(max_length=100)
    post_code = models.ForeignKey(PostCode, on_delete=models.CASCADE, related_name="suburbs")
    zone = models.ForeignKey(PostageZone, on_delete=models.CASCADE,blank=True,null=True,default="")
    created = models.DateTimeField(default=timezone.now)
    state = models.CharField(max_length=500,blank=False,null=False)

    class Meta:
        verbose_name = 'Suburb Mapping'
        verbose_name_plural = 'Suburb Mapping'

    def __str__(self):
        return self.name
