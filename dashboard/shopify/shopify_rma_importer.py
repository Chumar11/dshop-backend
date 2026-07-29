import requests, json, logging
from dashboard.models import *
from configparser import ConfigParser
from django.conf import settings
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional
from django.utils.dateparse import parse_datetime
from dashboard.shopify.shopify_rma_api_single import shopify_rma_api_single
import os


class ShopifyRMAFetcher:
    def __init__(
            self,
            config_path='./dashboard/shopify_config.ini',
            section='shopify_config_primary',
            verbose=False,
            script_key='ShopifyRmaImporter'
    ):
        self.config_path = config_path
        self.section = section
        self.script_key = script_key  # <--- NEW: used to differentiate last_run
        self.logger = logging.getLogger("dashboard.tasks.import_shopify_rma")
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
            raise FileNotFoundError(f"Configuration file not found: {self.config_path}")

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

        self.graphql_url = f"https://{self.store_name}/admin/api/{self.api_version}/graphql.json"
        self.headers = {
            'Content-Type': 'application/json',
            'X-Shopify-Access-Token': self.api_pass
        }

    def get_all_return_details_paginated(self) -> List[Dict]:
        """Fetch all return details from Shopify, handling pagination."""
        all_data = []
        total_return_orders = []
        has_next_page = True
        after_cursor = None
        now_utc = datetime.now(timezone.utc)
        start_datetime = (now_utc - timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M:%S')
        query_filter = f"updated_at:>='{start_datetime}'"
        print(f'query filter date: {query_filter}')
        page = 1

        while has_next_page:
            try:
                # self.logger.info(f"Fetching returns with after_cursor: {after_cursor}")
                query_params = {
                    "first": 200,
                    "cursor": after_cursor,
                    "query_filter": query_filter
                }
                query = self._build_all_returns_query(after_cursor)

                response = requests.post(
                    self.graphql_url,
                    headers=self.headers,
                    json={'query': query, 'variables': query_params}
                )

                if response.status_code != 200:
                    raise Exception(f"GraphQL request failed: {response.status_code} - {response.text}")

                data = response.json()
                if 'errors' in data:
                    self.logger.error(f'GraphQL errors: {data["errors"]}')
                    raise Exception(f"GraphQL errors: {data['errors']}")

                orders_data = data.get('data', {}).get('orders', {}).get('edges', [])
                self.logger.info(f"Fetched {len(orders_data)} orders in this batch (page {page})")

                # Only keep orders with refunds
                return_orders_data = [order['node'] for order in orders_data if order['node'].get('returns').get('edges')]
                # return_orders_data = []

                # for order_edge in orders_data:
                #     order = order_edge['node']
                #     if order.get('returns', {}).get('edges'):
                #         print(f"Order {order['name']} has returns:")
                #         for return_edge in order['returns']['edges']:
                #             return_data = return_edge['node']
                #             print(f"  - Return ID: {return_data['id']}, Status: {return_data['status']}")
                        
                #         return_orders_data.append(order['node'])
                #         print(f"Order {order['node']['name']} has returns: {order['node']['returns']['edges']}")
                #     # else:
                #     #     print(f"Order {order['node']['name']} has no returns.")

                self.logger.info(f"Return Orders fetched: {len(return_orders_data)}")

                total_return_orders.extend(return_orders_data)
                page += 1

                for return_order in return_orders_data:
                    return_data = return_order.get('returns', {}).get('edges', [])
                    if not return_data:
                        continue

                    for return_edge in return_data:
                        return_node = return_edge['node']
                        return_id = return_node.get('id', '').split('/')[-1]
                        try:
                            single_return = shopify_rma_api_single(self.api_pass, self.store_name, self.api_version, return_node.get('id', ''))
                        except Exception as e:
                            self.logger.error(f"Error fetching {return_id} return data: Error: {str(e)}")
                        # map Return Data to Django Model
                        self._map_shopify_rma_to_django_model(single_return)

                    self.logger.info(f"Returns: {return_order.get('returns'). get('edges')}, Return Status: {return_order.get('returnStatus', 'N/A')}")


                page_info = data['data']['orders']['pageInfo']
                if page_info['hasNextPage']:
                    has_next_page = page_info['hasNextPage']
                    after_cursor = page_info['endCursor']
                has_next_page = page_info['hasNextPage']
                after_cursor = page_info['endCursor']

                self.logger.info(f"Fetched {len(return_orders_data)} returns, next page: {has_next_page}")
            except Exception as e:
                self.logger.error(f"Error fetching returns: {str(e)}")
                has_next_page = False

        self.logger.info(f"Total returns fetched: {len(total_return_orders)}")
        return total_return_orders

    def _build_all_returns_query(self, after_cursor: Optional[str] = None) -> str:
        after_clause = f'after: "{after_cursor}"' if after_cursor else ''
        return """
        query ($first: Int!, $cursor: String, $query_filter: String!) {
            orders(first: $first, after: $cursor, query:  $query_filter) {
                pageInfo {
                    hasNextPage
                    endCursor
                }
                edges {
                    node {
                        id
                        name
                        note
                        createdAt
                        closedAt
                        updatedAt
                        returnStatus
                        returns(first: 5) {
                            edges {
                                node {
                                    id
                                    status
                                    name
                                    returnLineItems(first: 5) {
                                        edges {
                                            node {
                                                id
                                                quantity
                                                returnReason
                                                returnReasonNote
                                                ... on ReturnLineItem { fulfillmentLineItem { lineItem { id sku } } }
                                            }
                                        }
                                    }
                                    refunds(first: 5) {
                                        edges {
                                            node {
                                                id
                                                note
                                                updatedAt
                                                transactions(first: 5) {
                                                    edges {
                                                        node {
                                                            id
                                                            gateway
                                                            status
                                                            createdAt
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        email
                        processedAt
                    }
                }
            }
        }
        """

    def _map_shopify_rma_to_django_model(self, return_data: Dict) -> List[Dict]:
        """Map Shopify GraphQL response to Neto API format"""
        mapped_returns = []

        try:
            # Extract the relevant return data from the Shopify response
            rma = return_data.get('data', {}).get('return', {})
            order = rma.get('order', {})
            orderId = order.get('name', '').replace('#', '')
            customer = order['customer']

            try:
                # Create RMA entry in the Django Rma model
                try:
                    rma_obj = Rma.objects.get(rma_id=rma.get('id', '').split('/')[-1])
                    # self.logger.info(f"RMA already exists: {rma_obj.rma_id}")
                    created = False
                except:
                    created = True
                    rma_obj = Rma(rma_id=rma.get('id', '').split('/')[-1])

                rma_obj.order_id=order.get('name', '').replace('#', '')
                rma_obj.invoice_number=rma.get('name', '')
                rma_obj.customer_username=customer.get('displayName', '')
                rma_obj.staff_username=''
                rma_obj.purchase_order_number=''
                rma_obj.internal_notes=''
                rma_obj.currency_code=order.get('currencyCode', '')
                rma_obj.rma_status=rma.get('status', '')
                rma_obj.shipping_refund_amount=rma.get('returnLineItems', {}).get('edges', [{}])[0].get('node', {}).get('restockingFee', {}).get('amountSet', {}).get('shopMoney', {}).get('amount', '0')
                rma_obj.shipping_refund_taxCode=''
                rma_obj.surcharge_refund_amount='0'
                rma_obj.refund_subtotal='0'
                rma_obj.refund_total='0'
                rma_obj.refund_tax_total='0'
                # rma_obj.tax_inclusive='true'
                rma_obj.date_issued=parse_datetime(rma.get('refunds', {}).get('edges', [{}])[0].get('node', {}).get('createdAt', ''))
                rma_obj.date_updated=parse_datetime(rma.get('refunds', {}).get('edges', [{}])[0].get('node', {}).get('updatedAt', ''))
                rma_obj.date_approved=parse_datetime(rma.get('approvedAt', ''))
                rma_obj.refunded_total=rma.get('refunds', {}).get('edges', [{}])[0].get('node', {}).get('totalRefundedSet', {}).get('shopMoney', {}).get('amount', '0')
                rma_obj.closed_timestamp=parse_datetime(rma.get('closedAt', ''))
                rma_obj.closed_user=''  # Not available in the provided data
                rma_obj.item_return_condition='';  # Not available in the provided data
                rma_obj.resolved_timestamp=parse_datetime(rma.get('resolvedAt', ''))
                rma_obj.resolved_user=''
                rma_obj.rma_outcome=''
                rma_obj.rma_reason=rma.get('returnReason', '')
                rma_obj.ticket_number=''

                try:
                    rma_obj.save()
                    self.logger.info(f'Rma updated_at: {rma_obj.date_updated}')
                except Exception as error:
                    self.logger.error("RmaError:", orderId, error)

                self.logger.info(f"RMA processed: {rma_obj.rma_id} for order {order.get('name', '')} updated_at: {rma_obj.date_updated}")
            except Exception as error:
                self.logger.error(f"Error processing RMA: {error}")
                return

            # -------------------------RmaLine Mapping-----------------------------
            # Processing return line items
            try:
                rma_lineItems = rma.get('returnLineItems', {}).get('edges', [])
                for rma_lineItem in rma_lineItems:
                    lineItem_node = rma_lineItem.get('node', {})

                    try:
                        try:
                            rma_line_obj = RmaLines.objects.get(rma_line_id=lineItem_node.get('id', '').split('/')[-1])
                            # self.logger.info(f"RMA Line already exists: {rma_line_obj.rma_line_id}")
                            created = False
                        except:
                            rma_line_obj = RmaLines(rma_line_id=lineItem_node.get('id', '').split('/')[-1])
                            created = True

                        rma_line_obj.order_id=order['name']
                        rma_line_obj.sku=lineItem_node.get('sku', '')  #SKU
                        rma_line_obj.quantity=lineItem_node.get('quantity', 0)
                        rma_line_obj.product_name=lineItem_node.get('fulfillmentLineItem', '').get('lineItem', {}).get('name', '')
                        rma_line_obj.item_notes=lineItem_node.get('returnReasonNote', '')
                        rma_line_obj.item_number=lineItem_node.get('id', '')  #Item ID (not clearly available)
                        rma_line_obj.extra=''  #Not available
                        rma_line_obj.refund_subtotal=lineItem_node.get('restockingFee', {}).get('amountSet', {}).get('shopMoney', {}).get('amount', '0')
                        rma_line_obj.tax='0'  #Not available
                        rma_line_obj.tax_code=''  #Not available
                        rma_line_obj.warehouse_id='0'  #Not available
                        rma_line_obj.warehouse_name=''  #Not available
                        rma_line_obj.warehouse_reference=''  #Not available
                        rma_line_obj.resolution_outcome=''  #Not available
                        rma_line_obj.return_reason=lineItem_node.get('returnReason', '')
                        rma_line_obj.item_status_type=''  #Not available
                        rma_line_obj.item_status=''  #Not available
                        rma_line_obj.resolution_status=rma.get('status', '')  #Resolution status (same as RMA status)
                        rma_line_obj.manufacturer_claims=''  #Not available
                        rma_line_obj.is_restock_issued=False  #Default to false

                        try:
                            rma_line_obj.save()
                        except Exception as error:
                            self.logger.error("RmaLinesError:", orderId, error)

                        self.logger.info(f"RMA Line processed: {rma_line_obj.rma_line_id} for RMA {rma_obj.rma_id}")
                    except Exception as error:
                        self.logger.error(f"Error processing RmaLine: {error}")
                        continue
            except Exception as error:
                self.logger.error(f"Error processing RmaLines: {error}")

            # -------------------------Refunds Mapping-----------------------------
            # Processing refunds
            try:
                refunds = rma.get('refunds', {}).get('edges', [])
                for refund_edge in refunds:
                    refund_node = refund_edge.get('node', {})
                    transactions = order.get('transactions', [])
                    
                    # Calculate refund amount by summing refund line item subtotals and taxes
                    refund_amount = Decimal(0)
                    for refund_line_item in refund_node.get('refundLineItems', {}).get('edges', []):
                        line_item_data = refund_line_item.get('node', {})
                        refund_amount += Decimal(line_item_data.get('subtotalSet', {}).get('shopMoney', {}).get('amount', '0'))
                        refund_amount += Decimal(line_item_data.get('totalTaxSet', {}).get('shopMoney', {}).get('amount', '0'))

                    # Fallback if no refund amount is found, use totalRefundedSet
                    if refund_amount == 0:
                        refund_amount = Decimal(refund_node.get('totalRefundedSet', {}).get('shopMoney', {}).get('amount', '0'))

                    # Refund status can be set from note, or use a default if not set
                    
                    date_refunded = parse_datetime(transactions[0].get('processedAt', ''))
                    if date_refunded:
                        refund_status = 'Refunded'
                    elif not date_refunded:
                        date_refunded = None
                        refund_status = "Incomplete"

                    # transactions = refund_node.get('transactions', {}).get('edges', [])
                    if transactions:
                        payment_method_id = transactions[0].get('node', {}).get('id', '')
                        payment_method_name = transactions[0].get('node', {}).get('gateway', '')

                    try:
                        # Check if Refund already exists, otherwise create it
                        try:
                            p_refund = Refunds.objects.get(refund_id=refund_node['id'].split('/')[-1])
                            # self.logger.info(f"Refund already exists: {p_refund.refund_id}")
                            created = False
                        except:
                            p_refund = Refunds(refund_id=refund_node['id'].split('/')[-1])
                            created = True

                        # Map data to Refunds model
                        p_refund.order_id = order['name'].replace('#', '')
                        p_refund.refund_amount = refund_node.get('totalRefundedSet', {}).get('shopMoney', {}).get('amount', '0')
                        p_refund.payment_method_id = rma.get('order', {}).get('transactions', {})[0].get('id', '').split('/')[-1]
                        p_refund.payment_method_name = rma.get('order', {}).get('transactions', {})[0].get('paymentMethod', '')
                        p_refund.date_issued = refund_node.get('createdAt', '')
                        p_refund.date_refunded = refund_node.get('updatedAt', '')
                        p_refund.refund_status = refund_status

                        try:
                            p_refund.save()
                            self.logger.info(f'Refund updated_at: {p_refund.date_refunded}')
                        except Exception as e:
                            self.logger.error("RefundsError:", orderId, error)

                        self.logger.info(f"RMA Line processed: {rma_line_obj.rma_line_id} for RMA {rma_obj.rma_id}")
                    except Exception as error:
                        self.logger.error(f"Error processing Refund: {error}")

            except Exception as error:
                self.logger.error(f"Error processing Refunds: {error}")
                
        except Exception as error:
            self.logger.error(f"Error processing RMA Lines: {error}")

        return mapped_returns


# ====== Usage ======
# Shopify credentials are loaded from dashboard/shopify_config.ini.
# Never hardcode access tokens in this file or commit them to Git.

def run_all_stores(
    config_path='./dashboard/shopify_config.ini',
    verbose=False
):
    """
    NEW helper function that loops over ALL sections named [shopify_config_*]
    and runs the importer for each store. This allows multiple shops in one go.
    """
    logger = logging.getLogger("dashboard.tasks.import_shopify_rma")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.addHandler(ch)

    config = ConfigParser()
    if not config.read(config_path):
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    sections = [sec for sec in config.sections() if sec.startswith('shopify_config_')]
    if not sections:
        logger.warning("No [shopify_config_*] sections found in the INI file!")
        return

    for sec in sections:
        logger.info(f"--- Starting import for section [{sec}] ---")
        rma_importer = ShopifyRMAFetcher(
            config_path=config_path,
            section=sec,
            verbose=verbose,
            # Each section (or script) could optionally have a unique script_key here:
            script_key='ShopifyRmaImporter'
        )
        return_orders = rma_importer.get_all_return_details_paginated()
        logger.info(f"--- Finished import for section [{sec}] ---")