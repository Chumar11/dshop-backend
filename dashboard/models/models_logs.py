from django.db import models
from django.utils import timezone

class Logs(models.Model):
    log = models.CharField(max_length=500, blank=True, null=True, verbose_name='Log')
    event = models.TextField(blank=True, null=True, verbose_name='Event')
    date_added = models.DateTimeField(blank=True, null=True, default=timezone.now, verbose_name='Date Added')
    item_id = models.CharField(max_length=100, blank=True, null=True, verbose_name='Item ID')

    class Meta:
        verbose_name = 'Log'
        verbose_name_plural = 'Logs'
        managed = True

    def __str__(self):
        return self.log

