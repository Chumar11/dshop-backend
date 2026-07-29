from __future__ import absolute_import, unicode_literals
import os
from celery import Celery
from celery.schedules import crontab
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


app.conf.beat_schedule = {
    # Shopify Product Import
    'shopify-product-import': {
        'task': 'dashboard.tasks.import_shopify_products',
        'schedule': crontab(minute=0, hour='*/3'),  # Every 3 hours
    },
    # Shopify Order Import
    'shopify-order-import': {
        'task': 'dashboard.tasks.import_shopify_orders',
        'schedule': crontab(minute=0),  # Every hour
    },
    # Shopify RMA Import
    'shopify-rma-import': {
        'task': 'dashboard.tasks.import_shopify_rma',
        'schedule': crontab(minute=0),  # Every hour
    },
}
