# /dshopdash/dashboard/management/commands/import_shopify_products.py

from django.core.management.base import BaseCommand, CommandError
from dashboard.shopify.shopify_product_importer import run_all_stores
import pdb

class Command(BaseCommand):
    help = "Import products from Shopify into the Django application (incremental updates) for ALL configured stores."

    def add_arguments(self, parser):
            parser.add_argument('--dry-run', action='store_true', dest='dry_run', help='Logs actions without modifying the database' )
            parser.add_argument('--start-date', type=str, dest='start_date', help='Start date for product updates (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ)', default=None )
            parser.add_argument('--end-date', type=str, dest='end_date', help='End date for product updates (YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ)', default=None )

    def handle(self, *args, **options):
        # Determine verbosity level (Django passes --verbosity option)
        verbosity = options.get('verbosity', 1)
        verbose = verbosity > 1

        self.stdout.write("Starting Shopify product import...")

        try:
            # Instead of importing only one store, now run ALL [shopify_config_*]
            run_all_stores(
                config_path='./dashboard/shopify_config.ini',
                verbose=verbose,
                dry_run=options.get('dry_run', False),
                start_date=options.get('start_date'),
                end_date=options.get('end_date'),
            )
            self.stdout.write(self.style.SUCCESS("Shopify product import completed successfully for all stores."))
        except Exception as e:
            # Log any critical failure
            self.stderr.write(self.style.ERROR(f"Shopify product import failed: {e}"))
            raise CommandError(f"Shopify product import failed: {e}")
