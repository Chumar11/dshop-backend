import csv
import os
from collections import defaultdict

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from spare_parts.models import SpareParts, SpareTemplates, PartsImages


def to_int(value):
    if value in ("", None):
        return None
    return int(value)


def to_float(value):
    if value in ("", None):
        return None
    return float(value)


def to_str(value):
    if value in (None,):
        return None
    return value


class Command(BaseCommand):
    help = (
        "Import SpareParts / SpareTemplates / PartsImages from exported old-schema CSV files "
        "and generate old->new id mapping CSVs."
    )

    def add_arguments(self, parser):
        parser.add_argument("--new-db", default="default")
        parser.add_argument("--spareparts-csv", required=True)
        parser.add_argument("--spareparts-parts-m2m-csv", required=True)
        parser.add_argument("--partsimages-csv", required=True)
        parser.add_argument(
            "--result-dir",
            default=os.path.join(settings.BASE_DIR, "migration_results"),
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        new_db = options["new_db"]
        spareparts_csv = options["spareparts_csv"]
        spareparts_parts_m2m_csv = options["spareparts_parts_m2m_csv"]
        partsimages_csv = options["partsimages_csv"]
        result_dir = options["result_dir"]
        dry_run = options["dry_run"]

        os.makedirs(result_dir, exist_ok=True)

        spareparts_rows = self.read_csv(spareparts_csv)
        m2m_rows = self.read_csv(spareparts_parts_m2m_csv)
        partsimages_rows = self.read_csv(partsimages_csv)

        template_links = self.parse_template_links(m2m_rows)
        template_old_ids = set(template_links.keys())

        old_part_pk_to_new_part_pk = {}
        old_template_pk_to_new_template_pk = {}

        spareparts_map_rows = []
        sparetemplates_map_rows = []
        partsimages_map_rows = []

        try:
            with transaction.atomic(using=new_db):
                # import normal parts
                for row in spareparts_rows:
                    old_id = to_int(row["id"])
                    if not self.is_part_row(row):
                        continue

                    payload = {
                        "part_id": to_int(row.get("part_id")),
                        "sku": row.get("sku"),
                        "part_name": to_str(row.get("part_name")),
                        "stock": row.get("stock") or "In Stock",
                        "part_image": to_str(row.get("part_image")),
                        "user_created_id": to_int(row.get("user_created_id")),
                        "date_created": row.get("date_created") or None,
                        "template_id": to_str(row.get("template_id")),
                        "product_name_id": to_int(row.get("product_name_id")),
                        "spare_type": to_str(row.get("spare_type")),
                        "part_length": to_int(row.get("part_length")),
                        "part_width": to_int(row.get("part_width")),
                        "part_height": to_int(row.get("part_height")),
                        "part_weight": to_float(row.get("part_weight")),
                        "quantity": to_int(row.get("quantity")),
                        "requested_quantity": to_int(row.get("requested_quantity")),
                        "status": to_str(row.get("status")),
                        "last_updated_by_id": to_int(row.get("last_updated_by_id")),
                    }

                    if dry_run:
                        obj = None
                        action = "dry-run"
                        new_id = None
                    else:
                        obj, action = self.upsert_sparepart(new_db, payload)
                        new_id = obj.pk
                        old_part_pk_to_new_part_pk[old_id] = new_id

                    spareparts_map_rows.append([
                        old_id,
                        new_id,
                        payload["part_id"],
                        payload["sku"],
                        payload["part_name"],
                        action,
                    ])

                # import templates
                for row in spareparts_rows:
                    old_id = to_int(row["id"])
                    if not self.is_template_row(row):
                        continue

                    template_id_value = to_int(row.get("part_id")) or old_id

                    payload = {
                        "template_id": template_id_value,
                        "sku": row.get("sku"),
                        "template_name": to_str(row.get("part_name")),
                        "product_name_id": to_int(row.get("product_name_id")),
                        "user_created_id": to_int(row.get("user_created_id")),
                        "date_created": row.get("date_created") or None,
                        "last_updated_by_id": to_int(row.get("last_updated_by_id")),
                        "status": to_str(row.get("status")),
                    }

                    if dry_run:
                        obj = None
                        action = "dry-run"
                        new_id = None
                    else:
                        obj, action = self.upsert_sparetemplate(new_db, payload)
                        new_id = obj.pk
                        old_template_pk_to_new_template_pk[old_id] = new_id

                    sparetemplates_map_rows.append([
                        old_id,
                        new_id,
                        template_id_value,
                        payload["sku"],
                        payload["template_name"],
                        action,
                    ])

                # rebuild template -> parts m2m
                if not dry_run:
                    for old_template_id, old_part_ids in template_links.items():
                        new_template_id = old_template_pk_to_new_template_pk.get(old_template_id)
                        if not new_template_id:
                            continue

                        template_obj = SpareTemplates.objects.using(new_db).get(pk=new_template_id)
                        new_part_ids = [
                            old_part_pk_to_new_part_pk[old_part_id]
                            for old_part_id in old_part_ids
                            if old_part_id in old_part_pk_to_new_part_pk
                        ]
                        template_obj.parts.set(
                            SpareParts.objects.using(new_db).filter(pk__in=new_part_ids)
                        )

                # import images
                if not old_part_pk_to_new_part_pk and not dry_run:
                    old_part_pk_to_new_part_pk = self.rebuild_part_mapping_from_existing(
                        new_db, spareparts_rows, template_old_ids
                    )

                for row in partsimages_rows:
                    old_id = to_int(row["id"])
                    old_part_id = to_int(row["part_id"])
                    new_part_id = old_part_pk_to_new_part_pk.get(old_part_id)

                    if not new_part_id:
                        partsimages_map_rows.append([
                            old_id, None, old_part_id, None,
                            row.get("part_image"), "skipped", "No mapped part"
                        ])
                        continue

                    if dry_run:
                        partsimages_map_rows.append([
                            old_id, None, old_part_id, new_part_id,
                            row.get("part_image"), "dry-run", ""
                        ])
                        continue

                    existing = PartsImages.objects.using(new_db).filter(
                        part_id=new_part_id,
                        part_image=row.get("part_image"),
                        user_id=to_int(row.get("user_id")),
                        date_created=row.get("date_created") or None,
                    ).first()

                    if existing:
                        partsimages_map_rows.append([
                            old_id, existing.pk, old_part_id, new_part_id,
                            row.get("part_image"), "existing", ""
                        ])
                        continue

                    obj = PartsImages.objects.using(new_db).create(
                        part_id=new_part_id,
                        part_image=row.get("part_image"),
                        user_id=to_int(row.get("user_id")),
                        date_created=row.get("date_created") or None,
                    )
                    partsimages_map_rows.append([
                        old_id, obj.pk, old_part_id, new_part_id,
                        row.get("part_image"), "created", ""
                    ])

                if dry_run:
                    raise RuntimeError("Dry run rollback")

        except RuntimeError as exc:
            if "Dry run rollback" not in str(exc):
                raise

        self.write_csv(
            os.path.join(result_dir, "spareparts_to_spareparts.csv"),
            ["old_id", "new_id", "part_id", "sku", "part_name", "action"],
            spareparts_map_rows,
        )
        self.write_csv(
            os.path.join(result_dir, "spareparts_to_sparetemplates.csv"),
            ["old_id", "new_id", "template_id", "sku", "template_name", "action"],
            sparetemplates_map_rows,
        )
        self.write_csv(
            os.path.join(result_dir, "partsimages_to_partsimages.csv"),
            ["old_id", "new_id", "old_part_id", "new_part_id", "part_image", "action", "note"],
            partsimages_map_rows,
        )

        self.stdout.write(self.style.SUCCESS("Import and CSV generation complete."))

    def upsert_sparepart(self, new_db, payload):
        if payload["part_id"] is not None:
            obj, created = SpareParts.objects.using(new_db).update_or_create(
                part_id=payload["part_id"],
                defaults=payload,
            )
            return obj, "created" if created else "updated"

        obj = SpareParts.objects.using(new_db).filter(
            sku=payload["sku"],
            part_name=payload["part_name"],
            user_created_id=payload["user_created_id"],
            date_created=payload["date_created"],
        ).first()

        if obj:
            for field, value in payload.items():
                setattr(obj, field, value)
            obj.save(using=new_db)
            return obj, "updated"

        obj = SpareParts.objects.using(new_db).create(**payload)
        return obj, "created"

    def upsert_sparetemplate(self, new_db, payload):
        obj, created = SpareTemplates.objects.using(new_db).update_or_create(
            template_id=payload["template_id"],
            defaults=payload,
        )
        return obj, "created" if created else "updated"

    def rebuild_part_mapping_from_existing(self, new_db, spareparts_rows, template_old_ids):
        mapping = {}
        for row in spareparts_rows:
            old_id = to_int(row["id"])
            if not self.is_part_row(row):
                continue

            part_id = to_int(row.get("part_id"))
            obj = None

            if part_id is not None:
                obj = SpareParts.objects.using(new_db).filter(part_id=part_id).first()

            if not obj:
                obj = SpareParts.objects.using(new_db).filter(
                    sku=row.get("sku"),
                    part_name=row.get("part_name"),
                    user_created_id=to_int(row.get("user_created_id")),
                ).first()

            if obj:
                mapping[old_id] = obj.pk
        return mapping

    def parse_template_links(self, m2m_rows):
        """
        Supports common self-M2M column names:
        - from_spareparts_id / to_spareparts_id
        - from_spareparts_id_id / to_spareparts_id_id
        """
        links = defaultdict(list)

        for row in m2m_rows:
            keys = {k.lower(): k for k in row.keys()}

            from_key = (
                keys.get("from_spareparts_id")
                or keys.get("from_spareparts_id_id")
            )
            to_key = (
                keys.get("to_spareparts_id")
                or keys.get("to_spareparts_id_id")
            )

            if not from_key or not to_key:
                raise ValueError(
                    "Could not find M2M columns in spareparts_parts CSV. "
                    f"Available columns: {list(row.keys())}"
                )

            template_old_id = to_int(row[from_key])
            part_old_id = to_int(row[to_key])

            if template_old_id is not None and part_old_id is not None:
                links[template_old_id].append(part_old_id)

        return dict(links)

    def read_csv(self, path):
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def write_csv(self, path, headers, rows):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)
    
    def is_template_row(self, row):
        return (row.get("spare_type") or "").strip() == "SKU_TEMPLATE"

    def is_part_row(self, row):
        return (row.get("spare_type") or "").strip() == "SKU_PART"