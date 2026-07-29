from django.db import models

class SpareStatus(models.Model):
    status_name = models.CharField(max_length=100, unique=True, blank=True, null=True)
    def __str__(self):
        return self.status_name
