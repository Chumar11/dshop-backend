from django.db import models
from datetime import timedelta, date
from django.utils import timezone

def get_date():
    return date.today() + timedelta(days=14)

class ContainerTable(models.Model):
    container_id = models.AutoField(primary_key=True, unique=True, verbose_name='Container ID')
    container_status = models.CharField(max_length=500, choices=(('loading', 'Loading'), ('dispatched', 'Dispatched'),
                                                                 ('arrived', 'Arrived'), ('unloading', 'Unloading'),
                                                                 ('received', 'Received'),
                                                                 ('In-Yard', 'In-Yard')),
                                        default='loading', verbose_name='Container Status')
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Date Created', default=timezone.now)
    dispatched_date = models.DateField(blank=True, null=True, verbose_name='Dispatched Date', default=timezone.now)
    eta = models.DateField(blank=True, null=True, verbose_name='ETA', default=timezone.now() + timedelta(days=14))
    received_date = models.DateField(blank=True, null=True, verbose_name='Received Date')
    port_routing = models.CharField(max_length=32, blank=True, null=True, verbose_name='Port Routing')
    carrier_name = models.CharField(max_length=32, blank=True, null=True, verbose_name='Carrier Name')
    invoice_upload = models.FileField(blank=True, null=True, upload_to='files/%Y/%m/%d/', verbose_name='Invoice Upload')
    invoice_number = models.CharField(max_length=32,blank=True, null=True, verbose_name='Invoice Number')
    invoice_paid = models.CharField(max_length=500, choices=(('yes', 'Yes'), ('no', 'No')), default='no',
                                    verbose_name='Invoice Paid')
    notes = models.CharField(max_length=500, blank=True, null=True, verbose_name='Notes')
    locations = models.CharField(max_length=500,default='Brisbane')
    last_updated = models.DateTimeField(blank=True, null=True, verbose_name='Last Updated', default=timezone.now)
    editable = models.BooleanField(default=True, null=False, verbose_name='Editable')
    rollback = models.BooleanField(default=False, null=False, verbose_name='Rollback')

    class Meta:
        verbose_name = 'Container'
        verbose_name_plural = 'Containers'
        managed = True

    def __str__(self):
        return 'Container ID: %s' % self.container_id

class ContainerUploadFiles(models.Model):
    container_id = models.ForeignKey(ContainerTable, verbose_name=("Container ID"), on_delete=models.CASCADE)
    invoice_upload = models.FileField(blank=True, null=True, upload_to='files/%Y/%m/%d/', verbose_name='Invoice Upload')
    date_created = models.DateTimeField(blank=True, null=True, verbose_name='Date Created', default=timezone.now)

class ContainerSettingsModel(models.Model):
    locations = models.CharField(max_length=5000)