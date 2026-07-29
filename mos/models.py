from django.db import models


class IPWhitelist(models.Model):
    ip_address = models.CharField(max_length=45)

    def __str__(self):
        return self.ip_address