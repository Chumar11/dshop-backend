from celery import shared_task
import logging
from django.core.management import call_command

logger = logging.getLogger(__name__)


# Product import task (already exists)
@shared_task
def import_shopify_products():
    logger = logging.getLogger("dashboard.tasks.import_shopify_products")
    logger.info("===== Shopify Product Import Started =====")
    try:
        call_command("shopifyProductUpdate")
        logger.info("✅ Shopify Product Import Completed Successfully")
    except Exception as e:
        logger.exception(f"❌ Shopify Product Import Failed: {e}")


@shared_task
def import_shopify_orders():
    logger = logging.getLogger("dashboard.tasks.import_shopify_orders")
    logger.info("===== Shopify Order Import Started =====")
    try:
        call_command("shopifyOrderUpdate")
        logger.info("✅ Shopify Order Import Completed Successfully")
    except Exception as e:
        logger.exception(f"❌ Shopify Order Import Failed: {e}")


@shared_task
def import_shopify_rma():
    logger = logging.getLogger("dashboard.tasks.import_shopify_rma")
    logger.info("===== Shopify RMA Import Started =====")
    try:
        call_command("shopifyRmaUpdate")
        logger.info("✅ Shopify RMA Import Completed Successfully")
    except Exception as e:
        logger.exception(f"❌ Shopify RMA Import Failed: {e}")
