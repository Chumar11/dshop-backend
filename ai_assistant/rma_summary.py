import json

from django.db.models import Q

from rma.models import NewRma
from spare_parts.models import (
    SpareContainer,
    SpareContainerComments,
    SpecialSpareContainer,
    SpecialSpareContainerComments,
)

from .ollama import OllamaClient


RMA_SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "issues": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "missing_information": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "recommended_next_action": {"type": "string"},
        "risk_level": {
            "type": "string",
            "enum": ["low", "medium", "high", "unknown"],
        },
    },
    "required": [
        "summary",
        "issues",
        "missing_information",
        "recommended_next_action",
        "risk_level",
    ],
    "additionalProperties": False,
}


def _iso(value):
    return value.isoformat() if value else None


def _text(value, max_length=2500):
    value = (value or "").strip()
    return value[:max_length]


def find_rma(identifier):
    value = str(identifier).strip()
    query = Q(order_id__iexact=value) | Q(ticket_number__iexact=value)
    if value.isdigit():
        query |= Q(rma_id=int(value)) | Q(pk=int(value))
    return NewRma.objects.filter(query).order_by("-date_updated", "-timestamp").first()


def build_rma_context(rma):
    linked_containers = []

    for container in SpareContainer.objects.filter(rma=rma).order_by("-date_updated")[:10]:
        comments = [
            {
                "comment": _text(item.comments, 1000),
                "created_at": _iso(item.date_created),
            }
            for item in SpareContainerComments.objects.filter(container=container)
            .order_by("-date_created")[:10]
        ]
        linked_containers.append(
            {
                "type": "spare_container",
                "id": container.id,
                "name": container.container_name,
                "status": container.status,
                "warehouse": container.warehouse,
                "location": container.location,
                "part_number": container.part_number,
                "comments": comments,
            }
        )

    for container in SpecialSpareContainer.objects.filter(rma=rma).order_by("-date_updated")[:10]:
        comments = [
            {
                "comment": _text(item.comments, 1000),
                "created_at": _iso(item.date_created),
            }
            for item in SpecialSpareContainerComments.objects.filter(container=container)
            .order_by("-date_created")[:10]
        ]
        linked_containers.append(
            {
                "type": "special_container",
                "id": container.id,
                "name": container.container_name,
                "scid": container.scid,
                "status": container.status,
                "warehouse": container.warehouse,
                "location": container.location,
                "part_number": container.part_number,
                "comments": comments,
            }
        )

    return {
        "rma_id": rma.rma_id,
        "order_id": rma.order_id,
        "ticket_number": rma.ticket_number,
        "product_name": rma.product_name,
        "status": rma.rma_status,
        "reason": rma.rma_reason,
        "outcome": rma.rma_outcome,
        "return_condition": rma.item_return_condition,
        "warehouse": rma.warehouse,
        "internal_notes": _text(rma.internal_notes),
        "warehouse_comments": _text(rma.warehouse_comments),
        "office_comments": _text(rma.office_comments),
        "customer_support_comments": _text(rma.cust_support_comments),
        "processing_time": rma.processing_time,
        "issued_at": _iso(rma.date_issued),
        "updated_at": _iso(rma.date_updated),
        "resolved_at": _iso(rma.resolved_timestamp),
        "closed_at": _iso(rma.closed_timestamp),
        "linked_containers": linked_containers,
    }


def summarize_rma(rma):
    context = build_rma_context(rma)
    prompt = f"""
Analyze this DShop RMA record and return the requested structured assessment.

Rules:
- Use only facts present in the record.
- Do not invent a diagnosis, missing event, customer statement, or stock status.
- Clearly list genuinely missing information needed for the next decision.
- Recommendations are advisory and must require staff review.
- Use risk level high only for clear operational urgency, financial risk, safety concern,
  or a substantially overdue unresolved case. Use unknown when dates/details are insufficient.

RMA record:
{json.dumps(context, default=str)}
""".strip()
    analysis = OllamaClient().chat_json(
        [
            {
                "role": "system",
                "content": "You are a careful DShop RMA operations assistant.",
            },
            {"role": "user", "content": prompt},
        ],
        RMA_SUMMARY_SCHEMA,
    )
    analysis["risk_level"] = str(analysis.get("risk_level", "unknown")).lower()
    if analysis["risk_level"] not in {"low", "medium", "high", "unknown"}:
        analysis["risk_level"] = "unknown"
    return {
        "rma": context,
        "analysis": analysis,
        "advisory": "AI recommendations require staff review before any RMA action.",
    }
