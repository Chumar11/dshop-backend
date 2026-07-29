from django.core.management.base import BaseCommand
from django.conf import settings
from django.db import transaction
from django.utils import dateparse
import requests
import json
import logging
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from configparser import ConfigParser
import time, pdb

try:
    from backports.zoneinfo import ZoneInfo  # for Python <3.9
except ImportError:
    from zoneinfo import ZoneInfo
    print("Import zoneinfo from Python 3.9+")

# Import the models that need updating
from dashboard.models import (
    Products,
    ProductSettings,
    ProductCategories,
    Categories,
    Images,
    # WarehouseQuantity,
)

class ShopifyProductImporter:
    """Handles fetching Shopify products and importing them into Django models."""
    
    def __init__(
        self,
        config_path='./dashboard/shopify_config.ini',
        section='shopify_config_primary',
        verbose=False,
        script_key='ShopifyProductImporter',
        **options
    ):
        self.dry_run = options.get('dry_run', False)
        self.start_date = options.get('start_date')
        self.end_date = options.get('end_date')
        self.config_path = config_path
        self.section = section
        self.script_key = script_key
        self.logger = logging.getLogger("dashboard.tasks.import_shopify_products")

        # Set logging level based on verbosity
        self.logger.setLevel(logging.DEBUG if verbose else logging.INFO)
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
        formatter = logging.Formatter("%(asctime)s [ShopifyImport] %(levelname)s: %(message)s")
        console_handler.setFormatter(formatter)
        if not self.logger.handlers:
            self.logger.addHandler(console_handler)

        # Read configuration
        config = ConfigParser()
        if not config.read(self.config_path):
            raise FileNotFoundError(f"Configuration file not found: {self.config_path}")

        if not config.has_section(self.section):
            raise ValueError(
                f"INI file does not contain a section named [{self.section}]. "
                f"Sections found: {config.sections()}"
            )

        # Shopify API credentials and settings
        self.api_key = config.get(self.section, 'API_KEY')
        self.api_pass = config.get(self.section, 'API_PASSWORD')
        self.store_name = config.get(self.section, 'SHOP_NAME')
        self.api_version = config.get(self.section, 'API_VERSION', fallback='2025-01')
        self.logger.info(f"Shopify_config.ini variables: {self.store_name} - {self.api_key} - {self.api_version}")

        # Last successful import timestamp
        raw_last_run = config.get(self.section, 'last_run', fallback=None)
        last_run_dict = {}
        if raw_last_run:
            try:
                last_run_dict = json.loads(raw_last_run)
                if not isinstance(last_run_dict, dict):
                    last_run_dict = {'default': str(raw_last_run)}
            except json.JSONDecodeError:
                last_run_dict = {'default': str(raw_last_run)}

        last_run_str = last_run_dict.get(self.script_key, None)
        if last_run_str:
            try:
                last_dt = datetime.fromisoformat(last_run_str)
            except ValueError:
                last_dt = datetime.strptime(last_run_str, "%Y-%m-%dT%H:%M:%S")
                last_dt = last_dt.replace(tzinfo=ZoneInfo("Australia/Brisbane"))
            else:
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=ZoneInfo("Australia/Brisbane"))
                else:
                    last_dt = last_dt.astimezone(ZoneInfo("Australia/Brisbane"))
            last_dt_utc = last_dt.astimezone(timezone.utc)
            self.last_run = last_dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            default_dt = datetime(2025, 2, 18, tzinfo=ZoneInfo("Australia/Brisbane"))
            default_dt_utc = default_dt.astimezone(timezone.utc)
            self.last_run = default_dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            self.logger.info(
                f"No last_run found for script_key={self.script_key} in config section [{self.section}], "
                f"defaulting to {self.last_run}"
            )

        # Prepare warehouse mappings
        self.warehouse_map = {}
        if config.has_section('WarehouseMappings'):
            for loc_id, mapping in config.items('WarehouseMappings'):
                loc_id = loc_id.strip()
                vals = [v.strip() for v in mapping.split(',')]
                if len(vals) >= 3:
                    wh_id, wh_name, wh_ref = vals[0], vals[1], vals[2]
                elif len(vals) == 1:
                    wh_id = vals[0]
                    wh_name = ''
                    wh_ref = ''
                else:
                    continue
                self.warehouse_map[loc_id] = (wh_id, wh_name, wh_ref)
        self.logger.debug(f"Warehouse mappings: {self.warehouse_map}")

    def fetch_products(self, after_cursor=None, start_date=None, end_date=None):
        """Fetch products from Shopify using GraphQL API with cursor-based pagination."""
        start_time = time.time()
        graphql_endpoint = f"https://{self.store_name}/admin/api/{self.api_version}/graphql.json"
        self.logger.debug(f"Constructed GraphQL endpoint: {graphql_endpoint}")

        # Validate endpoint format
        if '.myshopify.com.myshopify.com' in graphql_endpoint:
            self.logger.error(f"Invalid GraphQL endpoint: {graphql_endpoint}. Likely caused by incorrect SHOP_NAME.")
            raise ValueError(f"Invalid GraphQL endpoint: {graphql_endpoint}. Ensure SHOP_NAME is the subdomain only (e.g., 'dshop-com-au').")

        # Construct the query filter for updated_at date range
        query_filter = ""
        if start_date and end_date:
            # Validate date formats
            try:
                parsed_start = datetime.strptime(start_date, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                parsed_end = datetime.strptime(end_date, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                if parsed_start >= parsed_end:
                    self.logger.error(f"Invalid date range: start_date ({start_date}) must be before end_date ({end_date})")
                    raise ValueError(f"Invalid date range: start_date ({start_date}) must be before end_date ({end_date})")
                query_filter = f"updated_at:>{start_date} and updated_at:<{end_date}"
                self.logger.info(f"Using custom date range for query filter: {query_filter}")
            except ValueError as e:
                self.logger.error(f"Invalid date format for start_date ({start_date}) or end_date ({end_date}): {e}")
                raise ValueError(f"Invalid date format for start_date ({start_date}) or end_date ({end_date}): {e}")
        elif start_date:
            try:
                datetime.strptime(start_date, "%Y-%m-%dT%H:%M:%SZ")
                query_filter = f"updated_at:>{start_date}"
                self.logger.info(f"Using custom start_date for query filter: {query_filter}")
            except ValueError as e:
                self.logger.error(f"Invalid date format for start_date ({start_date}): {e}")
                raise ValueError(f"Invalid date format for start_date ({start_date}): {e}")
        elif self.last_run:
            last_run_dt = datetime.strptime(self.last_run, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            start_dt = last_run_dt - timedelta(hours=1)
            start_dt_str = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            query_filter = f"updated_at:>{start_dt_str}"
            self.logger.info(f"Using last_run + 1 hour for query filter: {query_filter}")
        else:
            default_start = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
            query_filter = f"updated_at:>{default_start}"
            self.logger.info(f"Using default last 3 hours for query filter: {query_filter}")

        # GraphQL query
        query = """
        query ($first: Int!, $after: String, $query: String) {
            products(first: $first, after: $after, query: $query) {
                edges {
                    node {
                        id
                        title
                        vendor
                        productType
                        bodyHtml
                        createdAt
                        updatedAt
                        status
                        publishedAt
                        variants(first: 50) {
                            edges {
                                node {
                                    id
                                    sku
                                    inventoryItem {
                                        id
                                    }
                                    price
                                }
                            }
                        }
                        images(first: 50) {
                            edges {
                                node {
                                    id
                                    url
                                    originalSrc
                                    src
                                    altText
                                }
                            }
                        }
                    }
                    cursor
                }
                pageInfo {
                    hasNextPage
                    endCursor
                }
            }
        }
        """
        variables = {"first": 250}
        if after_cursor:
            variables["after"] = after_cursor
        if query_filter:
            variables["query"] = query_filter

        headers = {
            "X-Shopify-Access-Token": self.api_pass,
            "Content-Type": "application/json"
        }
        payload = {"query": query, "variables": variables}

        try:
            response = requests.post(graphql_endpoint, headers=headers, json=payload)
            response.raise_for_status()
        except requests.RequestException as e:
            raise Exception(f"Failed to fetch products: {e}")

        if response.status_code != 200:
            raise Exception(f"Shopify GraphQL API error: {response.status_code}")

        data = response.json()
        products_data = data.get("data", {}).get("products", {}).get("edges", [])
        has_next_page = data.get("data", {}).get("products", {}).get("pageInfo", {}).get("hasNextPage", False)
        next_cursor = data.get("data", {}).get("products", {}).get("pageInfo", {}).get("endCursor", None) if has_next_page else None

        # Transform GraphQL response
        transformed_products = []
        total_variants = 0
        total_images = 0
        for edge in products_data:
            node = edge["node"]
            product = {
                "id": node["id"].split("/")[-1],
                "title": node.get("title"),
                "vendor": node.get("vendor"),
                "product_type": node.get("productType"),
                "body_html": node.get("bodyHtml"),
                "created_at": node.get("createdAt"),
                "updated_at": node.get("updatedAt"),
                "status": node.get("status"),
                "published_at": node.get("publishedAt"),
                "variants": [
                    {
                        "id": variant_edge["node"]["id"].split("/")[-1],
                        "sku": variant_edge["node"].get("sku"),
                        "inventory_item_id": variant_edge["node"]["inventoryItem"]["id"].split("/")[-1],
                        "price": variant_edge["node"].get("price")
                    }
                    for variant_edge in node.get("variants", {}).get("edges", [])
                ],
                "images": [
                    {
                        # "id": image_edge["node"].get("altText"),
                        # "thumbhash": image_edge["node"].get("thumbhash"),
                        # "url": image_edge["node"].get("url"),
                        # "originalSrc": image_edge["node"].get("originalSrc"),
                        "src": image_edge["node"].get("src"),
                        "alt": image_edge["node"].get("altText"),
                    }
                    for image_edge in node.get("images", {}).get("edges", [])
                ]
            }
            total_variants += len(product["variants"])
            total_images += len(product["images"])
            transformed_products.append(product)

        end_time = time.time()
        execution_time = end_time - start_time
        self.logger.info(
            f"fetch_shopify_products: Processed {len(products_data)} products, "
            f"{total_variants} variants, {total_images} images in {execution_time:.2f} seconds"
        )
        return transformed_products, next_cursor

    def run(self):
        """Executes the full import process: fetch, process, and update state."""
        start_time = datetime.now(tz=ZoneInfo("Australia/Brisbane"))
        self.logger.info(f"===== Shopify Product Import: START for [{self.section}] =====")
        self.logger.info(f"[{self.section}] last_run (UTC): {self.last_run}")

        # Validate and format date inputs
        start_date = self.start_date
        end_date = self.end_date

        # Validate and format date inputs
        if start_date:
            try:
                parsed_start = dateparse.parse_datetime(start_date) or dateparse.parse_date(start_date)
                if not parsed_start:
                    raise ValueError("Invalid start date format")
                if isinstance(parsed_start, datetime):
                    start_date = parsed_start.strftime("%Y-%m-%dT%H:%M:%SZ")
                else:
                    start_date = parsed_start.strftime("%Y-%m-%d")
            except ValueError:
                self.logger.info(f"Error: Invalid start date '{start_date}'. Use YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ")
                return
        else:
            start_date = self.last_run
        if end_date:
            try:
                parsed_end = dateparse.parse_datetime(end_date) or dateparse.parse_date(end_date)
                if not parsed_end:
                    raise ValueError("Invalid end date format")
                if isinstance(parsed_end, datetime):
                    end_date = parsed_end.strftime("%Y-%m-%dT%H:%M:%SZ")
                else:
                    # If only date is provided, set to end of day
                    parsed_end = datetime.combine(parsed_end, datetime.max.time())
                    end_date = parsed_end.strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                self.logger.info(f"Error: Invalid end date '{end_date}'. Use YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ")
                return

        # Initialize counters and cursor
        created_count = 0
        updated_count = 0
        would_create_count = 0
        would_update_count = 0
        after_cursor = None
        page_num = 1
        updated_times = []

        while True:
            try:
                products_data, next_cursor = self.fetch_products(after_cursor, start_date, end_date)
                self.logger.info(f"Fetched total products: {len(products_data)}")
            except Exception as e:
                self.logger.info(f"Error fetching products: {e}")
                return

            page_start_time = time.time()
            total_variants_processed = 0
            total_images_processed = 0

            for data in products_data:
                product_id = data.get('id')
                created_at = data.get('created_at')
                updated_at = data.get('updated_at')
                # self.logger.info(f"Import product ID {product_id} - updated_at={updated_at}")

                # Map top-level product fields
                product_title = data.get('title') or ""
                vendor = data.get('vendor')
                product_type = data.get('product_type') or "Uncategorized"
                description_html = data.get('body_html')

                # Process each variant as a separate product record
                for variant in data.get('variants', []):
                    total_variants_processed += 1
                    sku = variant.get('sku') or str(variant.get('id'))
                    if not sku:
                        sku = str(variant.get('id'))
                    self.logger.info(f"Processing product - {sku} - updated_at={updated_at}")

                    variant_id = variant.get('id')
                    inventory_item_id = variant.get('inventory_item_id')
                    price = variant.get('price')
                    # Use the variant id (or inventory_item_id) as the inventory_id
                    inv_id = variant_id or inventory_item_id

                    # Prepare field dictionaries for Products and ProductSettings.
                    # Only include non-blank values.
                    prod_fields = {}
                    prod_set_fields = {}

                    # Map name/title (both models)
                    if product_title:
                        prod_fields['name'] = product_title
                        prod_set_fields['name'] = product_title

                    # Map brand/vendor into ProductSettings.supplier and also Products.brand
                    if vendor:
                        prod_fields['brand'] = vendor
                        prod_set_fields['supplier'] = vendor

                    # Map product_type into Products.category_names and ProductSettings.external_name
                    prod_fields['product_type'] = product_type
                    prod_fields['category_names'] = product_type
                    prod_set_fields['external_name'] = product_title

                    # Map pricing fields
                    try:
                        if price is not None:
                            prod_fields['default_price'] = Decimal(str(price))
                    except (ValueError, TypeError):
                        self.logger.warning(f"Invalid price format for SKU '{sku}': {price}")

                    # Map dates (convert from Shopify ISO strings to UTC timezone-aware datetimes)
                    if created_at:
                        dt = dateparse.parse_datetime(created_at)
                        if dt:
                            dt_utc = dt.astimezone(timezone.utc)
                            prod_fields['date_added'] = dt_utc
                            prod_fields['date_added_utc'] = dt_utc
                            prod_set_fields['date_added'] = dt_utc
                    if updated_at:
                        dt = dateparse.parse_datetime(updated_at)
                        if dt:
                            dt_utc = dt.astimezone(timezone.utc)
                            prod_fields['date_updated'] = dt_utc
                            prod_fields['date_updated_utc'] = dt_utc

                    # Set external_id from Shopify product id
                    if product_id:
                        prod_set_fields['external_id'] = str(product_id)

                    # Set active status based on Shopify product status or published_at
                    status = data.get('status')
                    if status:
                        is_active_flag = True if status.lower() == 'active' else False
                    else:
                        is_active_flag = True if data.get('published_at') else False
                    prod_fields['is_active'] = is_active_flag
                    prod_set_fields['is_active'] = is_active_flag

                    # Begin a transaction per variant update
                    with transaction.atomic():
                        # Update or create main Products record
                        try:
                            prod_obj = Products.objects.get(sku=sku)
                            created = False
                        except Products.DoesNotExist:
                            created = True
                            prod_obj = Products(sku=sku)
                        # Always initialize fields_changed as empty list
                        fields_changed = []

                        if created:
                            # For new products, assign fields if not blank
                            for field, value in prod_fields.items():
                                if value not in [None, ""]:
                                    setattr(prod_obj, field, value)
                            if self.dry_run:
                                would_create_count += 1
                                self.logger.info(f"[Dry-run] Would create product SKU '{sku}' (Name: {prod_obj.name})")
                            else:
                                try:
                                    prod_obj.save()
                                    created_count += 1
                                    self.logger.info(f"Created product SKU '{sku}'")
                                except Exception as e:
                                    self.logger.error(f"Error saving new product SKU '{sku}': {e}")
                                    continue
                        else:
                            # For existing products, update fields if different
                            for field, new_value in prod_fields.items():
                                old_value = getattr(prod_obj, field)
                                if new_value not in [None, ""] and old_value != new_value:
                                    fields_changed.append((field, old_value, new_value))
                                    setattr(prod_obj, field, new_value)
                            if fields_changed:
                                if self.dry_run:
                                    would_update_count += 1
                                    changes_list = []
                                    for field, old_val, new_val in fields_changed:
                                        if field == "description":
                                            changes_list.append("description updated")
                                        else:
                                            changes_list.append(f"{field} from '{old_val}' to '{new_val}'")
                                    changes_str = "; ".join(changes_list)
                                    self.logger.info(f"[Dry-run] Would update product SKU '{sku}': {changes_str}")
                                else:
                                    try:
                                        prod_obj.save()
                                        updated_count += 1
                                        self.logger.info(f"Updated product SKU '{sku}'")
                                    except Exception as e:
                                        self.logger.error(f"Error updating product SKU '{sku}': {e}")
                                        continue

                        # Update or create ProductSettings (lookup by sku)
                        try:
                            prod_set_obj = ProductSettings.objects.get(sku=sku)
                            prod_set_created = False
                        except ProductSettings.DoesNotExist:
                            prod_set_obj = ProductSettings(sku=sku)
                            prod_set_created = True

                        for field, value in prod_set_fields.items():
                            if value not in [None, ""]:
                                setattr(prod_set_obj, field, value)
                        # If inventory_id is not yet set, set it from the Shopify variant id
                        if inv_id and (prod_obj.inventory_id is None or prod_set_obj.inventory_id is None):
                            prod_obj.inventory_id = inv_id
                            prod_set_obj.inventory_id = inv_id
                        if not self.dry_run:
                            try:
                                prod_set_obj.save()
                                self.logger.info(f"{'Created' if prod_set_created else 'Updated'} productSetting SKU: {sku}")
                            except Exception as e:
                                self.logger.error(f"Failed to save productSetting SKU '{sku}': {e}")
                                continue

                        # Update or create Categories record
                        if product_type.lower() != "uncategorized":
                            try:
                                category_obj, created = Categories.objects.update_or_create(
                                    category_name=product_type,
                                    defaults={'active': True}
                                )
                                self.logger.info(f"{'Created' if created else 'Updated'} category: {product_type}")
                            except Exception as e:
                                self.logger.error(f"Error creating/updating category '{product_type}': {e}")
                                continue
                        else:
                            self.logger.debug(f"Skipping category creation for Uncategorized product: {sku}")
                            category_obj = None

                        self.logger.info(f"{'Created' if created else 'Updated'} category: {product_type}")

                        # Update or create ProductCategories
                        if not self.dry_run and category_obj and category_obj.id:
                            try:
                                product_category, created = ProductCategories.objects.update_or_create(
                                    sku=sku,
                                    category_id=category_obj.id,    # unique
                                    defaults={
                                        'inventory_id': prod_obj.inventory_id,
                                        'category_name': category_obj.category_name
                                    }
                                )
                                self.logger.info(f"{'Created' if created else 'Updated'} ProductCategories mapping for SKU '{sku}'")
                            except Exception as e:
                                self.logger.error(f"Error updating/creating ProductCategories for SKU '{sku}': {e}")
                                continue
                        else:
                            if self.dry_run:
                                self.logger.info(f"[Dry-run] Skipping ProductCategories creation/update")
                            elif not category_obj:
                                self.logger.warning(f"Skipping ProductCategories creation/update - category_obj not found")

                        # Update the Products.category_names field
                        prod_obj.category_names = product_type
                        if not self.dry_run:
                            prod_obj.save(update_fields=['category_names'])

                        # Update Images
                        if data.get('images') is not None:
                            self.logger.info(f"Processing images for SKU '{sku}'")
                            for img in data['images']:
                                total_images_processed += 1
                                image_url = img.get('src') or img.get('url')
                                image_name = img.get('alt') or img.get('alt_text') or "Main"
                                timestamp_str = ""
                                if self.dry_run:
                                    self.logger.info(f"[Dry-run] Would create/update image for SKU '{sku}' with URL '{image_url}'")
                                else:
                                    try:
                                        image_obj, created = Images.objects.update_or_create(
                                            sku=sku,
                                            url=image_url,
                                            defaults={
                                                'inventory_id': prod_obj.inventory_id,
                                                'name': image_name,
                                                'timestamp': timestamp_str
                                            }
                                        )
                                        # self.logger.info(f"{'Created' if created else 'Updated'} image for SKU '{sku}' with URL '{image_url}'")
                                    except Exception as e:
                                        self.logger.error(f"Error updating/creating image for SKU '{sku}' with URL '{image_url}': {e}")
                                        continue

                if data.get('updated_at'):
                    try:
                        ut = datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
                        updated_times.append(ut.astimezone(ZoneInfo("Australia/Brisbane")))
                    except:
                        pass

            page_end_time = time.time()
            page_execution_time = page_end_time - page_start_time
            self.logger.info(
                f"Processed page {page_num}: {len(products_data)} products, "
                f"{total_variants_processed} variants, {total_images_processed} images "
                f"in {page_execution_time:.2f} seconds"
            )
            page_num += 1
            if not next_cursor:
                break
            self.logger.info(f"Next cursor: {next_cursor}")
            after_cursor = next_cursor

        if updated_times:
                new_last_run = max(updated_times)

        new_last_run = start_time
        new_last_str_utc = new_last_run.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        # -------------------------------------------------------------------------
        # NEW: read the config, parse the JSON last_run dictionary, update our key,
        # and write back the JSON string into config.
        # -------------------------------------------------------------------------
        config = ConfigParser()
        config.read(self.config_path)
        existing_val = config.get(self.section, 'last_run', fallback=None)
        last_run_dict = {}
        if existing_val:
            try:
                last_run_dict = json.loads(existing_val)
                if not isinstance(last_run_dict, dict):
                    last_run_dict = {'default': str(existing_val)}
            except:
                last_run_dict = {'default': str(existing_val)}

        # Update (or set) our script_key
        last_run_dict[self.script_key] = new_last_str_utc

        # Write it back as a JSON string
        if not self.dry_run:
            config.set(self.section, 'last_run', json.dumps(last_run_dict))
            with open(self.config_path, 'w') as cf:
                config.write(cf)
        # -------------------------------------------------------------------------

        self.logger.info(f"[{self.section}] Updated last_run => {new_last_str_utc} under key {self.script_key}")
        if self.dry_run:
            self.logger.info(f"Dry-run complete. Would have created {would_create_count} and updated {would_update_count} product(s).")
        else:
            self.logger.info(f"ShopifyProductUpdate complete: {created_count} product(s) created, {updated_count} product(s) updated.")
            self.logger.info(f"===== Shopify Product Import: END for [{self.section}] =====")

def run_all_stores(
    config_path='./dashboard/shopify_config.ini',
    verbose=False,
    **options
):
    """
    Helper function that loops over all sections named [shopify_config_*]
    and runs the importer for each store, allowing multiple shops in one go.
    """
    logger = logging.getLogger("dashboard.tasks.import_shopify_products")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG if verbose else logging.INFO)
    formatter = logging.Formatter("%(asctime)s [ShopifyImport] %(levelname)s: %(message)s")
    ch.setFormatter(formatter)
    if not logger.handlers:
        logger.addHandler(ch)
    logger.info("Starting run_all_stores for Shopify product import")

    # logger.debug(f"Reading configuration from {config_path}")
    config = ConfigParser()
    if not config.read(config_path):
        logger.error(f"Configuration file not found: {config_path}")
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    sections = [s for s in config.sections() if s.startswith('shopify_config_')]
    if not sections:
        logger.warning("No [shopify_config_*] sections found in the INI file!")
        return

    for sec in sections:
        logger.info(f"--- Starting import for section [{sec}] ---")
        try:
            importer = ShopifyProductImporter(
                config_path=config_path,
                section=sec,
                verbose=verbose,
                script_key='ShopifyProductImporter',
                dry_run=options.get('dry_run', False),
                start_date=options.get('start_date'),
                end_date=options.get('end_date')
            )
            importer.run()
            logger.info(f"--- Finished import for section [{sec}] ---")
        except Exception as e:
            logger.error(f"Import failed for section [{sec}]: {e}")
            raise
    logger.info("Completed run_all_stores for all configured stores")
