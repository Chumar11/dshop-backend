from __future__ import absolute_import, unicode_literals
import os
from celery import Celery
import logging.config
from django.conf import settings

# set the default Django settings module for the 'celery' program.
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dshopdash.settings')

app = Celery('dshopdash')
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django app configs.
app.autodiscover_tasks()

# @app.task(bind=True, ignore_result=True)
# def debug_task(self):
#     print(f'Request: {self.request!r}')


# Shopify product, order, and RMA schedules now run as Supabase Edge
# Functions. Their Celery tasks and management commands remain available for
# manual fallback, but Beat must not schedule them or each sync would run twice.
app.conf.beat_schedule = {}
