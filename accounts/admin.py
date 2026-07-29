from django.contrib import admin
from .models import Token, UserSession, GmailAuth

# Register your models here.

admin.site.register(Token)
admin.site.register(UserSession)
admin.site.register(GmailAuth)