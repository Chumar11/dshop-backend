import os, pdb
import requests, logging, json, time
from configparser import ConfigParser
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from django.db import transaction
# from django.utils.dateparse import parse_datetime
from django.db import models

try:
    from backports.zoneinfo import ZoneInfo  # for Python <3.9
    print("Using backports.zoneinfo for compatibility with Python <3.9")
except ImportError:
    from zoneinfo import ZoneInfo
    print("Using zoneinfo from Python 3.9+")

# Import Django models for orders and related data
from dashboard.models.models_orders import Orders, OrderLine, OrderPayment, ExtraOptions, StickyNotes, eBay

from orders.models import OrderList

# Define the cutoff date (17 Feb 2025) in Brisbane time (UTC+10)
CUTOFF_DATE = datetime(2025, 2, 19, 0, 0, 0, tzinfo=ZoneInfo("Australia/Brisbane"))

class ShopifyOrderImporter:
    """Handles fetching Shopify orders and importing them into Django models."""

    def __init__(
        self,
        config_path='./dashboard/shopify_config.ini',
        section='shopify_config_primary',
        verbose=False,
        script_key='ShopifyOrderImporter'
    ):
        self.config_path = config_path
        self.section = section
        self.script_key = script_key  # <--- NEW: used to differentiate last_run
        self.logger = logging.getLogger("dashboard.tasks.import_shopify_orders")
        # Set logging level based on verbosity
        self.logger.setLevel(logging.DEBUG if verbose else logging.INFO)
        # Optionally add a console handler for real-time output
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
        formatter = logging.Formatter("%(asctime)s [ShopifyImport] %(levelname)s: %(message)s")
        console_handler.setFormatter(formatter)
        if not self.logger.handlers:
            self.logger.addHandler(console_handler)

        # Read configuration
        config = ConfigParser()
        if not config.read(self.config_path):
            raise FileNotFoundError(f"Config file not found: {self.config_path}")

        if not config.has_section(self.section):
            raise ValueError(
                f"INI file does not contain a section named [{self.section}]. "
                f"Sections found: {config.sections()}"
            )

        # Shopify API credentials and settings
        self.api_key    = config.get(self.section, 'API_KEY')
        self.api_pass   = config.get(self.section, 'API_PASSWORD')
        self.store_name = config.get(self.section, 'SHOP_NAME')
        # API version (use default if not provided)
        self.api_version = config.get(self.section, 'API_VERSION', fallback='2023-01')


        self.graphql_url = (
            f"https://{self.store_name}/admin/api/{self.api_version}/graphql.json"
        )

        self.headers = {
            "Content-Type": "application/json",
            "X-Shopify-Access-Token": self.api_pass,
        }

        # Last successful import timestamp (for incremental fetch)
        # -------------------------------------------------------------------------
        # NEW: interpret the 'last_run' value as a JSON dictionary of script keys.
        # If it fails to parse, treat it as an old single string under 'default'.
        # Then extract self.script_key from that dictionary.
        # -------------------------------------------------------------------------
        raw_last_run = config.get(self.section, 'last_run', fallback=None)
        last_run_dict = {}
        if raw_last_run:
            try:
                # Attempt JSON parse
                last_run_dict = json.loads(raw_last_run)
                if not isinstance(last_run_dict, dict):
                    # If not a dict, make it a dict
                    last_run_dict = {'default': str(raw_last_run)}
            except:
                # Fallback: keep old single string under 'default'
                last_run_dict = {'default': str(raw_last_run)}

        # Attempt to pull our script-specific timestamp; if not present, we fallback
        last_run_str = last_run_dict.get(self.script_key, None)

        if last_run_str:
            # parse it the same way as before
            try:
                last_dt = datetime.fromisoformat(last_run_str)
            except Exception:
                # Fallback for older format: try adding offset if missing
                last_dt = datetime.strptime(last_run_str, "%Y-%m-%dT%H:%M:%S")
                # Assume this time is local (UTC+10) if no timezone provided
                last_dt = last_dt.replace(tzinfo=ZoneInfo("Australia/Brisbane"))
            else:
                # If parsed and has no tzinfo, assume it's in Brisbane time
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=ZoneInfo("Australia/Brisbane"))
                else:
                    # Convert to Brisbane time zone
                    last_dt = last_dt.astimezone(ZoneInfo("Australia/Brisbane"))

            # Convert to UTC with a 'Z' suffix
            last_dt_utc = last_dt.astimezone(timezone.utc)
            self.last_run = last_dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            # If no last_run for this script, default to a date ensuring we fetch all
            default_start_datetime = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.last_run = default_start_datetime
            self.logger.info(f"No last_run found for script_key={self.script_key} in config section [{self.section}], "
                             f"defaulting to {self.last_run}")
        # -------------------------------------------------------------------------

        # Prepare warehouse mappings
        self.warehouse_map = {}  # {str(location_id): (warehouse_id, warehouse_name, warehouse_ref)}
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

    def fetch_orders(self):
        """Fetches orders created since the last run timestamp using Shopify API (with pagination)."""
        self.logger.info(f"[{self.section}] Fetching Shopify orders created after {self.last_run}...")


        graphql_endpoint = f"https://{self.store_name}/admin/api/{self.api_version}/graphql.json"
        self.logger.debug(f"Constructed GraphQL endpoint: {graphql_endpoint}")

        # Validate endpoint format
        if '.myshopify.com.myshopify.com' in graphql_endpoint:
            self.logger.error(f"Invalid GraphQL endpoint: {graphql_endpoint}. Likely caused by incorrect SHOP_NAME.")
            raise ValueError(f"Invalid GraphQL endpoint: {graphql_endpoint}. Ensure SHOP_NAME is the subdomain only (e.g., 'dshop-com-au').")


        orders = []
        has_next_page = True
        after_cursor = None
        page = 1

        # IMPORTANT: filter must be inlined, NOT a variable
        query_filter = f"updated_at:>='{self.last_run}'"

        while has_next_page:
            try:
                query = self._build_orders_query(after_cursor, query_filter)

                response = requests.post(
                    self.graphql_url,
                    headers=self.headers,
                    json={"query": query},
                    timeout=30,
                )

                if response.status_code == 429:
                    self.logger.warning("Rate limited by Shopify, sleeping 2s")
                    time.sleep(2)
                    continue

                if response.status_code != 200:
                    self.logger.error(f"[{self.section}] Shopify API returned error {response.status_code}: {response.text}")
                    raise Exception(f"Shopify API error {response.status_code}: {response.text}")

                payload = response.json()

                if payload.get("errors"):
                    raise Exception(f"GraphQL errors: {payload['errors']}")

                data = payload["data"]["orders"]
                edges = data["edges"]

                self.logger.info(
                    f"[{self.section}] Page {page}: fetched {len(edges)} orders"
                )

                for edge in edges:
                    orders.append(edge["node"])

                page_info = data["pageInfo"]
                has_next_page = page_info["hasNextPage"]
                after_cursor = page_info["endCursor"] if has_next_page else None
                page += 1
                time.sleep(0.2)
            except Exception as e:
                self.logger.error(f"Error fetching returns: {str(e)}")
                has_next_page = False

        self.logger.info(f"[{self.section}] Total orders fetched: {len(orders)}")
        return orders

    # ------------------------------------------------------------------
    # GraphQL query builder
    # ------------------------------------------------------------------
    def _build_orders_query(self, after_cursor, query_filter):
        after_clause = f', after: "{after_cursor}"' if after_cursor else ""

        return f"""
        {{
          orders(
            first: 50
            {after_clause}
            query: "{query_filter}"
          ) {{
            pageInfo {{
              hasNextPage
              endCursor
            }}
            edges {{
              node {{
                id
                name
                cancelledAt
                clientIp
                closedAt
                createdAt
                updatedAt
                email
                note
                sourceName
                taxesIncluded
                currencyCode
                displayFinancialStatus

                fulfillments {{ displayStatus location {{ id  }} }}

                totalPriceSet {{ shopMoney {{ amount }} }}
                subtotalPriceSet {{ shopMoney {{ amount }} }}
                totalTaxSet {{ shopMoney {{ amount }} }}
                totalDiscountsSet {{ shopMoney {{ amount }} }}

                shippingAddress {{
                  firstName lastName company
                  address1 address2 city province country zip phone
                }}

                billingAddress {{
                  firstName lastName company
                  address1 address2 city province country zip phone
                }}

                shippingLines(first: 5) {{
                  edges {{
                    node {{
                      price
                      taxLines {{ title priceSet {{ shopMoney {{ amount }} }} }}
                      title
                    }}
                  }}
                }}

                lineItems(first: 100) {{
                  edges {{
                    node {{
                      id
                      title
                      sku
                      quantity
                      fulfillableQuantity
                      fulfillmentStatus
                      originalUnitPriceSet {{ shopMoney {{ amount }} }}
                      discountedTotalSet {{ shopMoney {{ amount }} }}
                      taxLines {{ title rate priceSet {{ shopMoney {{ amount }} }} }}
                      customAttributes {{ key value }}
                    }}
                  }}
                }}

                transactions {{
                  id
                  gateway
                  kind
                  status
                  amountSet {{ shopMoney {{ amount }} }}
                  processedAt
                }}
              }}
            }}
          }}
        }}
        """

    # ------------------------------------------------------------------
    # Order processor (example implementation)
    # ------------------------------------------------------------------

    # @transaction.atomic
    def process_order(self, order_data):
        """Maps a single Shopify order JSON to Django model instances and update Order + Lines + Payments with relationships."""

        upated_at_str = order_data.get('updatedAt')
        if upated_at_str:
            try:
                order_created_at = datetime.fromisoformat(upated_at_str.replace('Z', '+00:00'))
                order_created_at = order_created_at.astimezone(ZoneInfo("Australia/Brisbane"))
            except Exception as e:
                self.logger.error(f"[{self.section}] Failed to parse updated_at: {upated_at_str} - {e}")
                return
            if order_created_at < CUTOFF_DATE:
                self.logger.info(
                    f"[{self.section}] Skipping order {order_data.get('order_number')} "
                    f"(created {order_created_at}, before cutoff)."
                )
                return
        else:
            self.logger.warning(f"[{self.section}] Order missing date updated_at. Skipping.")
            return

        with transaction.atomic():
            try:
                # Get or create order object
                order_id_str = order_data.get('name') or str(order_data.get('id'))
                # order_id_str = order_json.get('name') or str(order_json.get('id'))

                try:
                    order_obj = Orders.objects.get(order_id=order_id_str)
                    order_exists = True
                except Orders.DoesNotExist:
                    order_obj = Orders(order_id=order_id_str)
                    order_exists = False

                # Set all relations to None initially
                if not order_exists:
                    order_obj.order_line = None
                    order_obj.order_payment = None
                    order_obj.sticky_note = None

                # Basic fields
                total = Decimal(order_data.get('totalPriceSet', {}).get('shopMoney').get('amount', '0') or 0)
                subtotal = Decimal(order_data.get('subtotalPriceSet', {}).get('shopMoney').get('amount', '0') or 0)
                tax_total = Decimal(order_data.get('totalTaxSet', {}).get('shopMoney').get('amount') or 0)
                discount_total = Decimal(order_data.get('totalDiscountsSet', {}).get('shopMoney').get('amount') or 0)

                order_obj.shipping_option = None
                if order_data.get('shippingLines').get('edges'):
                    for shipping_line in order_data.get('shippingLines').get('edges'):
                        order_obj.shipping_option = shipping_line['node'].get('title')

                order_obj.delivery_instruction = order_data.get('note') or None
                order_obj.related_order_id = None
                order_obj.grand_total = total
                order_obj.client_ip_address = order_data.get('clientIp')
                order_obj.tax_inclusive = order_data.get('taxesIncluded')
                order_obj.order_tax = tax_total
                order_obj.surcharge_total = None
                order_obj.surcharge_taxable = None

                # Calculate shipping totals
                shipping_total = Decimal('0')
                shipping_tax = Decimal('0')
                if order_data.get('shippingLines'):
                    for ship_line in order_data['shippingLines']['edges']:
                        ship_line = ship_line['node']
                        shipping_total += Decimal(ship_line.get('priceSet', '0') or 0)
                        for tax_line in ship_line.get('taxLines', []):
                            shipping_tax += Decimal(tax_line.get('priceSet').get('shopMoney').get('amount', '0') or 0)
                order_obj.shipping_total = shipping_total
                order_obj.shipping_tax = shipping_tax
                order_obj.shipping_discount = discount_total

                # Handle dates
                created_at = order_data.get('createdAt')
                updated_at = order_data.get('updatedAt')
                date_placed_dt = None
                date_updated_dt = None
                try:
                    if created_at:
                        date_placed_dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    if updated_at:
                        date_updated_dt = datetime.fromisoformat(updated_at.replace('Z', '+00:00'))
                except Exception:
                    pass

                order_obj.date_placed = date_placed_dt
                order_obj.date_updated = date_updated_dt
                order_obj.date_invoiced = date_placed_dt
                order_obj.date_paid = date_updated_dt if order_data.get('financial_status') == 'paid' else None
                order_obj.date_required = None

                # Set order status
                fin_status = order_data.get('displayFinancialStatus')
                fulfill_status = order_data.get('fulfillment_status')
                if order_data.get('cancelledAt'):
                    order_obj.order_status = "Cancelled"
                else:
                    parts = []
                    if fin_status:
                        parts.append(fin_status.title())
                    if fulfill_status:
                        parts.append(fulfill_status.title())
                    order_obj.order_status = " / ".join(parts) if parts else None

                # Set order type and other fields
                order_obj.order_type = "POS" if order_data.get('location_id') else "Online" 
                order_obj.on_hold_type = None
                order_obj.email = order_data.get('email')
                order_obj.username = order_data.get('email')
                order_obj.sales_person = None

                # Handle customer references
                for i in range(1, 11):
                    setattr(order_obj, f"customer_ref_{i}", None)
                note_attrs = order_data.get('note_attributes', []) # pending
                if note_attrs:
                    idx = 1
                    for attr in note_attrs:
                        if idx > 10:
                            break
                        name = attr.get('name') or attr.get('key')
                        value = attr.get('value')
                        ref_text = f"{name}: {value}" if name and value else str(value)
                        setattr(order_obj, f"customer_ref_{idx}", ref_text[:500])
                        idx += 1

                # Set sales channel
                source_name = order_data.get('source_name') # pending
                order_obj.sales_channel = ("Shopify" if not source_name or source_name == "web"
                                         else f"Shopify ({source_name})")

                # Handle shipping address
                ship_addr = order_data.get('shippingAddress') or {}
                order_obj.ship_first_name = ship_addr.get('firstName')
                order_obj.ship_last_name = ship_addr.get('lastName')
                order_obj.ship_company = ship_addr.get('company')
                order_obj.ship_street_line_1 = ship_addr.get('address1')
                order_obj.ship_street_line_2 = ship_addr.get('address2')
                order_obj.ship_city = ship_addr.get('city')
                order_obj.ship_country = ship_addr.get('country')
                order_obj.ship_state = ship_addr.get('province')
                order_obj.ship_post_code = ship_addr.get('zip')
                order_obj.ship_phone = ship_addr.get('phone')
                order_obj.ship_fax = None

                # Handle billing address
                bill_addr = order_data.get('billingAddress') or {}
                order_obj.bill_first_name = bill_addr.get('firstName')
                order_obj.bill_last_name = bill_addr.get('lastName')
                order_obj.bill_company = bill_addr.get('company')
                order_obj.bill_street_line_1 = bill_addr.get('address1')
                order_obj.bill_street_line_2 = bill_addr.get('address2')
                order_obj.bill_city = bill_addr.get('city')
                order_obj.bill_country = bill_addr.get('country') or bill_addr.get('country_code')
                order_obj.bill_state = bill_addr.get('province')
                order_obj.bill_post_code = bill_addr.get('zip')
                order_obj.bill_phone = bill_addr.get('phone')
                order_obj.bill_fax = None

                # Handle product subtotal and discounts
                order_obj.product_subtotal = subtotal
                order_obj.purchase_order_number = None
                order_obj.coupon_code = None
                order_obj.coupon_discount = None

                discount_codes = order_data.get('discount_codes', []) # pending
                if discount_codes:
                    code_entry = discount_codes[0]
                    order_obj.coupon_code = code_entry.get('code')
                    order_obj.coupon_discount = Decimal(order_data.get('total_discounts', '0') or 0)

                # Set complete status
                if order_data.get('closedAt') or (fin_status == 'paid' and fulfill_status == 'fulfilled'):
                    order_obj.complete_status = "Complete"
                elif fin_status and fin_status != 'paid':
                    order_obj.complete_status = "Incomplete"
                else:
                    order_obj.complete_status = None

                # Save order first time without relationships
                order_obj.save()

                # Delete related objects if order exists
                if not order_exists:
                    self.delete_related_objects(order_id_str)

                # Process line items
                line_items = order_data.get("lineItems", {}).get("edges", [])
                first_line_instance = None

                # Create and save all line items
                for line_item in line_items:
                    item = line_item["node"]
                    order_line_id = item.get('id').split('/')[-1]

                    line_obj = OrderLine()
                    line_obj.order_id = order_id_str
                    line_obj.order_line_id = order_line_id
                    line_obj.sku = item.get('sku') or ""
                    line_obj.product_name = item.get('name') or item.get('title') or ""
                    line_obj.quantity = item.get('quantity') or 0
                    line_obj.unit_price = Decimal(item.get('originalUnitPriceSet', {}).get('shopMoney', {}).get('amount', '0') or 0)
                    line_obj.product_discount = Decimal(item.get('discountedTotalSet', {}).get('shopMoney', {}).get('amount', '0') or 0)

                    # Handle tax
                    line_obj.tax = None
                    line_obj.tax_code = None
                    for tax_line in item.get('taxLines', []):
                            line_obj.tax = Decimal(tax_line.get('priceSet').get('shopMoney').get('amount', '0') or 0)
                            line_obj.tax_code = tax_line.get('title') or tax_line.get('rate')


                    # Handle warehouse
                    warehouse_id = warehouse_name = warehouse_ref = None
                    if order_data.get('location_id'):       # pending
                        loc_key = str(order_data['location_id'])
                        if loc_key in self.warehouse_map:
                            warehouse_id, warehouse_name, warehouse_ref = self.warehouse_map[loc_key]

                    if order_data.get('fulfillments'):       # pending
                        for fulfillment in order_data['fulfillments']:
                            if fulfillment.get('location_id'):
                                f_items = fulfillment.get('line_items', [])
                                if any(li.get('id') == order_line_id for li in f_items):
                                    loc_key = str(fulfillment['location_id'])
                                    if loc_key in self.warehouse_map:
                                        warehouse_id, warehouse_name, warehouse_ref = self.warehouse_map[loc_key]
                                    break

                    line_obj.warehouse_id = warehouse_id
                    line_obj.warehouse_name = warehouse_name
                    line_obj.warehouse_reference = warehouse_ref
                    line_obj.shipping_method = None
                    line_obj.shipping_tracking = None

                    # Handle weight
                    weight_grams = item.get('grams')
                    if weight_grams is not None:
                        try:
                            line_obj.weight = Decimal(weight_grams) / Decimal(1000)
                        except Exception:
                            line_obj.weight = Decimal(weight_grams)
                    else:
                        line_obj.weight = None

                    # Set additional line item fields
                    line_obj.cubic = None
                    line_obj.article = None
                    line_obj.length = None
                    line_obj.width = None
                    line_obj.height = None
                    line_obj.transist_cover = None
                    line_obj.notes = None
                    line_obj.extra = None
                    line_obj.bin_loc = None

                    # Handle quantity shipped
                    if item.get('fulfillment_status') == 'fulfilled':
                        line_obj.quantity_shipped = item.get('quantity') or 0
                    elif item.get('fulfillableQuantity') is not None:
                        try:
                            ordered_qty = item.get('quantity') or 0
                            fulfillable = item.get('fulfillableQuantity') or 0
                            line_obj.quantity_shipped = ordered_qty - fulfillable
                        except:
                            line_obj.quantity_shipped = None

                    line_obj.coupon_discount = None
                    line_obj.external_system_identifier = "Shopify"
                    line_obj.external_order_reference = order_id_str
                    line_obj.external_order_line_reference = str(order_line_id)

                    # Save line item
                    line_obj.save()

                    # Keep track of first line item
                    if not first_line_instance:
                        first_line_instance = line_obj

                    # Handle extra options
                    props = item.get('properties') or item.get('note_attributes') or []
                    for prop in props:
                        name = prop.get('name') or prop.get('key')
                        val = prop.get('value').split('/')[-1]
                        if name and val is not None:
                            opt = ExtraOptions.objects.create(
                                order_id=order_id_str,
                                name=name,
                                value=str(val)
                            )
                            opt.save()
                            print(f"Extra option saved: {opt.id} for line {line_obj.id}")
                            if not line_obj.extra_options_id:
                                if opt and opt.id:
                                    line_obj.extra_options = opt
                                    line_obj.save()

                # Create and save payment if exists
                payment_instance = None
                if order_data.get('financial_status') in ("paid", "partially_paid", "partially_refunded", "refunded"):
                    pay_obj = OrderPayment(order_id=order_id_str)
                    txns = order_data.get('transactions', [])

                    if txns:
                        pay_obj.order_payment_id = str(txns[0].get('id') or "")
                        pay_obj.payment_type = txns[0].get('gateway') or txns[0].get('kind')
                        pay_obj.amount = Decimal(txns[0].get('amount', '0') or 0)

                        try:
                            pay_date = txns[0].get('processed_at')
                            if pay_date:
                                pay_obj.date_paid = datetime.fromisoformat(pay_date.replace('Z', '+00:00'))
                        except:
                            pay_obj.date_paid = date_updated_dt
                    else:
                        pay_obj.order_payment_id = order_id_str
                        pay_obj.payment_type = order_data.get('gateway') or fin_status
                        pay_obj.amount = order_obj.grand_total
                        pay_obj.date_paid = order_obj.date_updated if fin_status == 'paid' else None

                    pay_obj.save()
                    payment_instance = pay_obj

                # Create and save sticky note if exists
                sticky_instance = None
                if order_data.get('note'):
                    sticky = StickyNotes(
                        order_id=order_id_str,
                        title="Shopify Order Note",
                        description=order_data['note']
                    )
                    sticky.save()
                    sticky_instance = sticky

               # Update order with relationships - CHANGED THIS PART
                try:
                    # Fetch fresh order object
                    order_obj = Orders.objects.get(order_id=order_id_str)

                    if first_line_instance and first_line_instance.id:
                        order_obj.order_line = first_line_instance

                    if payment_instance and payment_instance.id:
                        order_obj.order_payment = payment_instance

                    if sticky_instance and sticky_instance.id:
                        order_obj.sticky_note = sticky_instance

                    # Save all relationships at once
                    order_obj.save()

                except Exception as e:
                    self.logger.error(f"[{self.section}] Failed to update relationships for order {order_id_str}: {str(e)}")
                    raise

                self.logger.info(f"[{self.section}] Imported Order {order_id_str} (new={not order_exists}): Order Date Update {order_obj.date_updated}")

            except Exception as e:
                self.logger.error(f"[{self.section}] Failed to process order {order_id_str}: {str(e)}")
                raise

        return order_obj


    # Add this function at the class level
    def truncate_fields(self, order_obj):
        """Truncate string fields to their maximum lengths"""
        for field in order_obj._meta.fields:
            if isinstance(field, models.CharField):
                value = getattr(order_obj, field.name)
                if value and len(str(value)) > field.max_length:
                    truncated = str(value)[:field.max_length]
                    self.logger.warning(
                        f"Truncating {field.name} from {len(value)} to {field.max_length} chars"
                    )
                    setattr(order_obj, field.name, truncated)
        return order_obj

    def delete_related_objects(self, order_id_str):
        try:
            # Delete using raw SQL if Django ORM fails
            from django.db import connection
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM dashboard_orderline WHERE order_id = %s", [order_id_str])
                cursor.execute("DELETE FROM dashboard_extraoptions WHERE order_id = %s", [order_id_str])
                cursor.execute("DELETE FROM dashboard_orderpayment WHERE order_id = %s", [order_id_str])
                cursor.execute("DELETE FROM dashboard_stickynotes WHERE order_id = %s", [order_id_str])
                cursor.execute("DELETE FROM dashboard_ebay WHERE order_id = %s", [order_id_str])
                # ... repeat for other tables
        except Exception as e:
            self.logger.error(f"Error deleting related objects: {e}")

    def run(self):
        """Executes the full import process: fetch, process, and update state."""
        start_time = datetime.now(tz=ZoneInfo("Australia/Brisbane"))
        self.logger.info(f"===== Shopify Order Import: START for [{self.section}] =====")
        self.logger.info(f"[{self.section}] last_run (UTC): {self.last_run}")
        orders_data = []
        try:
            orders_data = self.fetch_orders()
        except Exception as e:
            self.logger.error(f"[{self.section}] Failed to fetch orders from Shopify: {e}")
            raise

        imported_count = 0
        for order_json in orders_data:
            try:
                self.process_order(order_json)
                imported_count += 1
            except Exception as proc_err:
                order_number = order_json.get('name') or order_json.get('id')
                self.logger.error(f"[{self.section}] Error importing order {order_number}: {proc_err}", exc_info=True)
                # continue

        self.logger.info(f"[{self.section}] Processed {imported_count} orders out of {len(orders_data)} fetched.")

        new_last_run = start_time
        if orders_data:
            updated_times = []
            for order_json in orders_data:
                if order_json.get('updated_at'):
                    try:
                        ut = datetime.fromisoformat(order_json['updated_at'].replace('Z', '+00:00'))
                        updated_times.append(ut.astimezone(ZoneInfo("Australia/Brisbane")))
                    except:
                        pass
            if updated_times:
                new_last_run = max(updated_times)

        new_last_str = new_last_run.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")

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
        last_run_dict[self.script_key] = new_last_str

        # Write it back as a JSON string
        config.set(self.section, 'last_run', json.dumps(last_run_dict))
        with open(self.config_path, 'w') as cf:
            config.write(cf)
        # -------------------------------------------------------------------------

        self.logger.info(f"[{self.section}] Updated last_run => {new_last_str} under key {self.script_key}")
        self.logger.info(f"===== Shopify Order Import: END for [{self.section}] =====")

# ----------------------------------------------------------------------


def run_all_stores(
    config_path='./dashboard/shopify_config.ini',
    verbose=False
):
    """
    NEW helper function that loops over ALL sections named [shopify_config_*]
    and runs the importer for each store. This allows multiple shops in one go.
    """
    logger = logging.getLogger("dashboard.tasks.import_shopify_orders")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.addHandler(ch)

    config = ConfigParser()
    if not config.read(config_path):
        raise FileNotFoundError(f"Config file not found: {config_path}")

    sections = [s for s in config.sections() if s.startswith('shopify_config_')]
    if not sections:
        logger.warning("No [shopify_config_*] sections found in the INI file!")
        return

    for sec in sections:
        logger.info(f"--- Starting import for section [{sec}] ---")
        importer = ShopifyOrderImporter(
            config_path=config_path,
            section=sec,
            verbose=verbose,
            # Section unique script_key:
            script_key='ShopifyOrderImporter'
        )
        importer.run()
        logger.info(f"--- Finished import for section [{sec}] ---")
