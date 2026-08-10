import base64
import io
import json

from django.db.models import Q
from PIL import Image, UnidentifiedImageError

from spare_parts.models import SpareParts

from .ollama import OllamaClient


MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}

IMAGE_ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string"},
        "visible_damage": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "matching_candidates": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "properties": {
                    "sku": {"type": "string"},
                    "part_name": {"type": "string"},
                    "confidence": {"type": "integer", "minimum": 0, "maximum": 100},
                    "reason": {"type": "string"},
                },
                "required": ["sku", "part_name", "confidence", "reason"],
                "additionalProperties": False,
            },
        },
        "warnings": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
        "verification_steps": {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": 8,
        },
    },
    "required": [
        "description",
        "visible_damage",
        "matching_candidates",
        "warnings",
        "verification_steps",
    ],
    "additionalProperties": False,
}


class InvalidPartImage(ValueError):
    pass


def validate_image(uploaded_file):
    if uploaded_file.size > MAX_IMAGE_BYTES:
        raise InvalidPartImage("Image must be 8 MB or smaller.")
    image_bytes = uploaded_file.read()
    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            image.verify()
            image_format = image.format
    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidPartImage("Upload a valid JPEG, PNG, or WebP image.") from exc
    if image_format not in ALLOWED_IMAGE_FORMATS:
        raise InvalidPartImage("Only JPEG, PNG, and WebP images are supported.")
    return image_bytes


def build_candidate_catalog(hint="", part_id=None):
    queryset = SpareParts.objects.exclude(sku="").order_by("sku", "part_name")
    if part_id:
        queryset = queryset.filter(Q(pk=part_id) | Q(part_id=part_id))
    elif hint:
        queryset = queryset.filter(
            Q(sku__icontains=hint)
            | Q(part_name__icontains=hint)
            | Q(spare_type__icontains=hint)
        )

    candidates = [
        {
            "id": item.id,
            "part_id": item.part_id,
            "sku": item.sku,
            "part_name": item.part_name,
            "spare_type": item.spare_type,
            "dimensions_mm": {
                "length": item.part_length,
                "width": item.part_width,
                "height": item.part_height,
            },
            "weight": item.part_weight,
        }
        for item in queryset[:75]
    ]
    return candidates


def analyze_part_image(uploaded_file, hint="", part_id=None, user_prompt=""):
    image_bytes = validate_image(uploaded_file)
    candidates = build_candidate_catalog(hint=hint, part_id=part_id)
    encoded_image = base64.b64encode(image_bytes).decode("ascii")

    prompt = f"""
Analyze the uploaded spare-part image for DShop.

Tasks:
1. Describe only what is visibly present.
2. List visible damage. If none is clearly visible, return an empty list.
3. Suggest up to five matching candidates, but ONLY from the supplied catalog.
4. Give conservative confidence values. Never claim certainty from appearance alone.
5. Provide physical verification steps such as checking labels, connectors, dimensions,
   model compatibility, and part numbers.

User note: {user_prompt or 'None'}
Part/SKU hint: {hint or 'None'}
Candidate catalog:
{json.dumps(candidates, default=str)}
""".strip()

    analysis = OllamaClient().chat_json(
        [
            {
                "role": "system",
                "content": "You are a cautious warehouse part-image assistant.",
            },
            {
                "role": "user",
                "content": prompt,
                "images": [encoded_image],
            },
        ],
        IMAGE_ANALYSIS_SCHEMA,
    )

    catalog_by_sku = {
        str(item["sku"]).strip().lower(): item
        for item in candidates
        if item.get("sku")
    }
    validated_matches = []
    for match in analysis.get("matching_candidates", []):
        catalog_item = catalog_by_sku.get(str(match.get("sku", "")).strip().lower())
        if not catalog_item:
            continue
        try:
            confidence = int(match.get("confidence", 0))
        except (TypeError, ValueError):
            confidence = 0
        validated_matches.append(
            {
                "id": catalog_item["id"],
                "part_id": catalog_item["part_id"],
                "sku": catalog_item["sku"],
                "part_name": catalog_item["part_name"],
                "confidence": max(0, min(confidence, 100)),
                "reason": str(match.get("reason", "")).strip(),
            }
        )
    analysis["matching_candidates"] = validated_matches[:5]

    return {
        "analysis": analysis,
        "candidate_count": len(candidates),
        "advisory": (
            "Image matches are suggestions only. Verify the label, dimensions, connectors, "
            "and product compatibility before selecting a SKU."
        ),
    }
