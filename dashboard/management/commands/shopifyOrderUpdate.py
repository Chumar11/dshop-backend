# /home/shihab/dshopdev/dshopdash/dashboard/management/commands/import_shopify_orders.py

from django.core.management.base import BaseCommand, CommandError
from dashboard.shopify.shopify_order_importer import run_all_stores

class Command(BaseCommand):
    help = "Import orders from Shopify into the Django application (incremental updates) for ALL configured stores."

    def handle(self, *args, **options):
        # Determine verbosity level (Django passes --verbosity option)
        verbosity = options.get('verbosity', 1)
        verbose = verbosity > 1

        self.stdout.write("Starting Shopify order import...")

        try:
            # Instead of importing only one store, now run ALL [shopify_config_*]
            run_all_stores(
                config_path='./dashboard/shopify_config.ini',
                verbose=verbose
            )
            self.stdout.write("Starting order import run_all_stores")
        except Exception as e:
            # Log any critical failure
            self.stderr.write(self.style.ERROR(f"Shopify order import failed: {e}"))
            raise CommandError(f"Shopify order import failed: {e}")

        self.stdout.write(self.style.SUCCESS("Shopify order import completed successfully for all stores."))