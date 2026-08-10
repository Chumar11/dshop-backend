import json

from django.db.models import Q

from dashboard.models import ContainerTable, Products
from rma.models import NewRma
from spare_parts.models import (
    PartSKU,
    SpareContainer,
    SpareParts,
    SpecialSpareContainer,
)
from warehouses.models import Warehouse

from .ollama import OllamaClient


SEARCH_PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "entity": {
            "type": "string",
            "enum": ["all", "parts", "skus", "warehouses", "containers", "rmas"],
        },
        "terms": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 5,
        },
        "status": {"type": "string"},
        "warehouse": {"type": "string"},
        "stock": {
            "type": "string",
            "enum": ["all", "in_stock", "need_stock"],
        },
        "limit": {
            "type": "integer",
            "minimum": 1,
            "maximum": 25,
        },
    },
    "required": ["entity", "terms", "status", "warehouse", "stock", "limit"],
    "additionalProperties": False,
}

ENTITY_KEYWORDS = {
    "rmas": ("rma", "return merchandise", "return request"),
    "containers": ("container", "containers", "cage"),
    "warehouses": ("warehouse", "warehouses"),
    "skus": ("sku", "skus", "product code"),
    "parts": ("part", "parts", "spare"),
}

KNOWN_STATUSES = {
    "requested": "Requested",
    "pending": "Pending",
    "completed": "Completed",
    "awaiting parts": "AwaitingParts",
    "awaitingparts": "AwaitingParts",
    "closed": "Closed",
    "processed": "Processed",
    "unprocessed": "Unprocessed",
    "available": "Available",
    "in use": "In Use",
    "loading": "loading",
    "dispatched": "dispatched",
    "arrived": "arrived",
    "unloading": "unloading",
    "received": "received",
    "in-yard": "In-Yard",
}

CONTROL_TERMS = {
    "show",
    "find",
    "search",
    "list",
    "get",
    "give",
    "need_stock",
    "in_stock",
    "stock",
    "status",
    "part",
    "parts",
    "spare",
    "sku",
    "skus",
    "warehouse",
    "warehouses",
    "container",
    "containers",
    "rma",
    "rmas",
}


def normalize_search_plan(plan):
    allowed_entities = {"all", "parts", "skus", "warehouses", "containers", "rmas"}
    allowed_stock = {"all", "in_stock", "need_stock"}

    entity = str(plan.get("entity", "all")).strip().lower()
    if entity not in allowed_entities:
        entity = "all"

    terms = plan.get("terms", [])
    if isinstance(terms, str):
        terms = [terms]
    terms = [str(term).strip()[:80] for term in terms if str(term).strip()][:5]

    stock = str(plan.get("stock", "all")).strip().lower()
    if stock not in allowed_stock:
        stock = "all"

    try:
        limit = int(plan.get("limit", 10))
    except (TypeError, ValueError):
        limit = 10

    return {
        "entity": entity,
        "terms": terms,
        "status": str(plan.get("status", "")).strip()[:100],
        "warehouse": str(plan.get("warehouse", "")).strip()[:100],
        "stock": stock,
        "limit": max(1, min(limit, 25)),
    }


def guard_search_plan(query, plan):
    """Cross-check model filters against explicit language in the user query."""
    query_lower = " ".join(str(query).lower().replace("_", " ").split())

    mentioned_entities = [
        entity
        for entity, keywords in ENTITY_KEYWORDS.items()
        if any(keyword in query_lower for keyword in keywords)
    ]
    if len(mentioned_entities) == 1:
        plan["entity"] = mentioned_entities[0]
    elif len(mentioned_entities) > 1:
        plan["entity"] = "all"

    need_stock_phrases = (
        "need stock",
        "needs stock",
        "low stock",
        "out of stock",
        "stock shortage",
        "no stock",
    )
    in_stock_phrases = ("in stock", "available stock", "stock available")
    if any(phrase in query_lower for phrase in need_stock_phrases):
        plan["stock"] = "need_stock"
    elif any(phrase in query_lower for phrase in in_stock_phrases):
        plan["stock"] = "in_stock"
    elif not any(word in query_lower for word in ("stock", "available")):
        plan["stock"] = "all"

    explicit_status = ""
    for phrase, canonical in KNOWN_STATUSES.items():
        if phrase in query_lower:
            explicit_status = canonical
            break
    plan["status"] = explicit_status

    if plan["warehouse"] and plan["warehouse"].lower() not in query_lower:
        plan["warehouse"] = ""

    cleaned_terms = []
    for term in plan["terms"]:
        normalized = term.lower().strip().replace("_", " ")
        if normalized in CONTROL_TERMS or normalized in KNOWN_STATUSES:
            continue
        if normalized == plan["warehouse"].lower():
            continue
        if normalized in need_stock_phrases or normalized in in_stock_phrases:
            continue
        cleaned_terms.append(term)
    plan["terms"] = cleaned_terms
    return plan


def build_search_plan(query, client=None):
    client = client or OllamaClient()
    prompt = f"""
Convert the user's DShop search request into a safe JSON search plan.

Entities:
- parts: spare parts and their stock/quantity
- skus: individual part SKUs and product SKUs
- warehouses: warehouse names
- containers: spare-part containers, special containers, and shipping containers
- rmas: return merchandise authorizations
- all: use only when the user clearly requests multiple entity types

Rules:
- Put identifiers, names, order numbers, invoice numbers, and free-text keywords in terms.
- Put a requested workflow status in status, otherwise use an empty string.
- Put a warehouse/location name in warehouse, otherwise use an empty string.
- Map low stock, out of stock, shortage, or needs stock to need_stock.
- Map available or in stock to in_stock.
- Do not invent filters that the user did not request.
- Use a limit between 1 and 25; default to 10.

User request: {query}
""".strip()
    raw_plan = client.chat_json(
        [
            {
                "role": "system",
                "content": "You only produce the requested JSON search plan.",
            },
            {"role": "user", "content": prompt},
        ],
        SEARCH_PLAN_SCHEMA,
    )
    return guard_search_plan(query, normalize_search_plan(raw_plan))


def _apply_terms(queryset, fields, terms):
    if not terms:
        return queryset
    query = Q()
    for term in terms:
        for field in fields:
            query |= Q(**{f"{field}__icontains": term})
    return queryset.filter(query)


def _iso(value):
    return value.isoformat() if value else None


def _part_results(plan):
    queryset = SpareParts.objects.all().order_by("sku", "part_name")
    queryset = _apply_terms(
        queryset,
        ["sku", "part_name", "part_id", "spare_type", "status", "template_id"],
        plan["terms"],
    )
    if plan["status"]:
        queryset = queryset.filter(status__icontains=plan["status"])
    if plan["stock"] == "need_stock":
        queryset = queryset.filter(Q(stock__iexact="Need Stock") | Q(quantity__lte=0))
    elif plan["stock"] == "in_stock":
        queryset = queryset.filter(stock__iexact="In Stock", quantity__gt=0)
    if plan["warehouse"]:
        queryset = queryset.filter(
            template_part__container__warehouse__icontains=plan["warehouse"]
        ).distinct()

    return [
        {
            "type": "part",
            "id": item.id,
            "part_id": item.part_id,
            "sku": item.sku,
            "part_name": item.part_name,
            "stock": item.stock,
            "status": item.status,
            "quantity": item.quantity,
            "requested_quantity": item.requested_quantity,
            "updated_at": _iso(item.date_updated),
        }
        for item in queryset[: plan["limit"]]
    ]


def _sku_results(plan):
    part_skus = PartSKU.objects.select_related(
        "spare_container",
        "special_container",
    ).order_by("part_sku_name")
    part_skus = _apply_terms(
        part_skus,
        ["part_sku_name", "part_sku_status"],
        plan["terms"],
    )
    if plan["status"]:
        part_skus = part_skus.filter(part_sku_status__icontains=plan["status"])
    if plan["warehouse"]:
        part_skus = part_skus.filter(
            Q(spare_container__warehouse__icontains=plan["warehouse"])
            | Q(special_container__warehouse__icontains=plan["warehouse"])
        )

    products = Products.objects.all().order_by("sku")
    products = _apply_terms(
        products,
        ["sku", "name", "parent_sku", "brand", "model", "product_type"],
        plan["terms"],
    )

    remaining = plan["limit"]
    results = []
    for item in part_skus[:remaining]:
        container = item.spare_container or item.special_container
        results.append(
            {
                "type": "part_sku",
                "id": item.id,
                "sku": item.part_sku_name,
                "status": item.part_sku_status,
                "container_id": container.id if container else None,
                "container_name": container.container_name if container else None,
                "warehouse": container.warehouse if container else None,
                "updated_at": _iso(item.date_updated),
            }
        )

    remaining = plan["limit"] - len(results)
    if remaining > 0:
        results.extend(
            {
                "type": "product_sku",
                "id": item.product_id,
                "sku": item.sku,
                "name": item.name,
                "brand": item.brand,
                "model": item.model,
                "product_type": item.product_type,
                "available_quantity": item.available_sell_quantity,
                "active": item.is_active,
            }
            for item in products[:remaining]
        )
    return results


def _warehouse_results(plan):
    queryset = Warehouse.objects.all().order_by("warehouse_name")
    terms = plan["terms"] + ([plan["warehouse"]] if plan["warehouse"] else [])
    queryset = _apply_terms(queryset, ["warehouse_name"], terms)
    return [
        {
            "type": "warehouse",
            "id": item.id,
            "warehouse_name": item.warehouse_name,
        }
        for item in queryset[: plan["limit"]]
    ]


def _container_results(plan):
    standard = SpareContainer.objects.select_related("template", "rma").order_by(
        "-date_updated"
    )
    standard = _apply_terms(
        standard,
        [
            "container_name",
            "comments",
            "location",
            "part_number",
            "warehouse",
            "template__sku",
            "rma__order_id",
            "rma__rma_id",
        ],
        plan["terms"],
    )
    special = SpecialSpareContainer.objects.select_related("rma").order_by("-date_updated")
    special = _apply_terms(
        special,
        [
            "container_name",
            "scid",
            "comments",
            "location",
            "part_number",
            "warehouse",
            "rma__order_id",
            "rma__rma_id",
        ],
        plan["terms"],
    )
    shipping = ContainerTable.objects.all().order_by("-last_updated")
    shipping = _apply_terms(
        shipping,
        [
            "container_id",
            "container_status",
            "port_routing",
            "carrier_name",
            "invoice_number",
            "locations",
            "notes",
        ],
        plan["terms"],
    )

    if plan["status"]:
        standard = standard.filter(status__icontains=plan["status"])
        special = special.filter(status__icontains=plan["status"])
        shipping = shipping.filter(container_status__icontains=plan["status"])
    if plan["warehouse"]:
        standard = standard.filter(
            Q(warehouse__icontains=plan["warehouse"])
            | Q(location__icontains=plan["warehouse"])
        )
        special = special.filter(
            Q(warehouse__icontains=plan["warehouse"])
            | Q(location__icontains=plan["warehouse"])
        )
        shipping = shipping.filter(locations__icontains=plan["warehouse"])

    results = []
    for item in standard[: plan["limit"]]:
        results.append(
            {
                "type": "spare_container",
                "id": item.id,
                "name": item.container_name,
                "status": item.status,
                "location": item.location,
                "warehouse": item.warehouse,
                "part_number": item.part_number,
                "template_sku": item.template.sku if item.template else None,
                "rma_id": item.rma.rma_id if item.rma else None,
                "updated_at": _iso(item.date_updated),
            }
        )

    remaining = plan["limit"] - len(results)
    if remaining > 0:
        for item in special[:remaining]:
            results.append(
                {
                    "type": "special_container",
                    "id": item.id,
                    "name": item.container_name,
                    "scid": item.scid,
                    "status": item.status,
                    "location": item.location,
                    "warehouse": item.warehouse,
                    "part_number": item.part_number,
                    "rma_id": item.rma.rma_id if item.rma else None,
                    "updated_at": _iso(item.date_updated),
                }
            )

    remaining = plan["limit"] - len(results)
    if remaining > 0:
        results.extend(
            {
                "type": "shipping_container",
                "id": item.container_id,
                "status": item.container_status,
                "location": item.locations,
                "carrier": item.carrier_name,
                "invoice_number": item.invoice_number,
                "eta": _iso(item.eta),
                "updated_at": _iso(item.last_updated),
            }
            for item in shipping[:remaining]
        )
    return results


def _rma_results(plan):
    queryset = NewRma.objects.all().order_by("-date_updated", "-timestamp")
    queryset = _apply_terms(
        queryset,
        [
            "rma_id",
            "order_id",
            "external_id",
            "product_name",
            "invoice_number",
            "ticket_number",
            "rma_reason",
            "rma_outcome",
            "item_return_condition",
            "warehouse",
        ],
        plan["terms"],
    )
    if plan["status"]:
        queryset = queryset.filter(rma_status__icontains=plan["status"])
    if plan["warehouse"]:
        queryset = queryset.filter(warehouse__icontains=plan["warehouse"])

    return [
        {
            "type": "rma",
            "id": item.id,
            "rma_id": item.rma_id,
            "order_id": item.order_id,
            "ticket_number": item.ticket_number,
            "product_name": item.product_name,
            "status": item.rma_status,
            "reason": item.rma_reason,
            "outcome": item.rma_outcome,
            "condition": item.item_return_condition,
            "warehouse": item.warehouse,
            "issued_at": _iso(item.date_issued),
            "updated_at": _iso(item.date_updated),
        }
        for item in queryset[: plan["limit"]]
    ]


def execute_inventory_search(plan):
    entity = plan["entity"]
    results = {}
    if entity in {"all", "parts"}:
        results["parts"] = _part_results(plan)
    if entity in {"all", "skus"}:
        results["skus"] = _sku_results(plan)
    if entity in {"all", "warehouses"}:
        results["warehouses"] = _warehouse_results(plan)
    if entity in {"all", "containers"}:
        results["containers"] = _container_results(plan)
    if entity in {"all", "rmas"}:
        results["rmas"] = _rma_results(plan)

    return {
        "plan": plan,
        "results": results,
        "total": sum(len(items) for items in results.values()),
    }


def search_inventory(query):
    plan = build_search_plan(query)
    return execute_inventory_search(plan)
