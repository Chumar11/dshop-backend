from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _
import rest_framework.authtoken.models


#   ~~~~~~~~~~~~~~~~~~ Default Token model overridden with new model ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
#   ~~~~~~~~~~~~~~~~~~ One user can have multiple token by here ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
class Token(rest_framework.authtoken.models.Token):
    '''
    The authorization token model.
    Create multi token per user - override default rest_framework Token class
    replace model one-to-one relationship with foreign key
    '''
    
    key = models.CharField(_("Key"), max_length=40, db_index=True, unique=True)
    # Foreign key relationship to user for many-to-one relationship
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name='auth_token',
        on_delete=models.CASCADE, verbose_name=_("User")
    )
    name = models.CharField(_("Name"), max_length=64)


class UserSession(models.Model):
    token = models.OneToOneField(Token, max_length=40, on_delete=models.CASCADE)
    expire_date = models.DateTimeField(_('expiry date'), db_index=True, null=True, blank=True)
    user = models.ForeignKey(getattr(settings, 'AUTH_USER_MODEL', 'auth.User'),
                             null=True, on_delete=models.CASCADE)
    user_agent = models.CharField(null=True, blank=True, max_length=200)
    last_activity = models.DateTimeField(auto_now=True)
    ip = models.GenericIPAddressField(null=True, blank=True, verbose_name='IP')


class GmailAuth(models.Model):
    secret_key = models.CharField(max_length=200, null=False, blank=False)
    password = models.CharField(max_length=200, null=False, blank=False)
    last_updated = models.DateTimeField(null=False, blank=False)
    lastupdated_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=False, on_delete=models.DO_NOTHING)
