import csv
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction, IntegrityError

from dashboard.models import Products


def normalize_value(value):
    if value == "":
        return None
    return value


def to_int(value):
    value = normalize_value(value)
    if value is None:
        return None
    return int(value)


def to_float(value):
    value = normalize_value(value)
    if value is None:
        return None
    return float(value)


def to_bool(value):
    value = normalize_value(value)
    if value is None:
        return None
    value = str(value).strip().lower()
    if value in {"true", "t", "1", "yes", "y"}:
        return True
    if value in {"false", "f", "0", "no", "n"}:
        return False
    return None


class Command(BaseCommand):
    help = (
        "Import dashboard_products from CSV, preserve IDs when possible, "
        "handle unique SKU conflicts safely, and reset sequence."
    )

    def add_arguments(self, parser):
        parser.add_argument("--csv", required=True, help="Path to dashboard_products.csv")
        parser.add_argument("--db", default="default", help="Database alias")
        parser.add_argument(
            "--result-dir",
            default=os.path.join(settings.BASE_DIR, "migration_results"),
            help="Directory for result CSV",
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        csv_path = options["csv"]
        db = options["db"]
        result_dir = options["result_dir"]
        dry_run = options["dry_run"]

        if db not in connections.databases:
            raise CommandError(f"Database alias '{db}' is not configured.")

        if not os.path.exists(csv_path):
            raise CommandError(f"CSV file not found: {csv_path}")

        os.makedirs(result_dir, exist_ok=True)

        rows = self.read_csv(csv_path)
        if not rows:
            self.stdout.write(self.style.WARNING("CSV is empty. Nothing to import."))
            return

        model_fields = {
            f.attname: f
            for f in Products._meta.concrete_fields
        }

        mapping_rows = []
        created_count = 0
        updated_count = 0
        skipped_count = 0
        error_count = 0

        for index, row in enumerate(rows, start=1):
            try:
                if "product_id" not in row:
                    raise CommandError("CSV must contain a 'product_id' column.")

                old_id = to_int(row.get("product_id"))
                if old_id is None:
                    skipped_count += 1
                    mapping_rows.append([index, None, None, "skipped", "missing product_id"])
                    continue

                payload = self.build_payload(row, model_fields)
                sku = payload.get("sku")

                if dry_run:
                    action, resolved_pk, note = self.resolve_action_preview(
                        db=db,
                        old_id=old_id,
                        sku=sku,
                    )
                    mapping_rows.append([index, old_id, resolved_pk, action, note])
                    continue

                with transaction.atomic(using=db):
                    obj, action, note = self.upsert_product(
                        db=db,
                        old_id=old_id,
                        payload=payload,
                    )

                mapping_rows.append([index, old_id, obj.pk if obj else None, action, note])

                if action == "created":
                    created_count += 1
                elif action in {"updated", "updated-by-sku"}:
                    updated_count += 1
                else:
                    skipped_count += 1

            except Exception as exc:
                error_count += 1
                mapping_rows.append([index, row.get("product_id"), None, "error", str(exc)])
                self.stdout.write(
                    self.style.ERROR(f"Row {index}: {exc}")
                )

        if not dry_run:
            self.reset_postgres_sequence(
                db_alias=db,
                table_name=Products._meta.db_table,
                pk_column=Products._meta.pk.column,
            )

        result_csv = os.path.join(result_dir, "dashboard_products_import_results.csv")
        self.write_csv(
            result_csv,
            ["row_number", "old_id", "new_id", "action", "note"],
            mapping_rows,
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Products import complete. "
                f"created={created_count}, updated={updated_count}, "
                f"skipped={skipped_count}, errors={error_count}"
            )
        )
        self.stdout.write(self.style.SUCCESS(f"Result CSV: {result_csv}"))

    def build_payload(self, row, model_fields):
        payload = {}

        for key, raw_value in row.items():
            if key not in model_fields:
                continue

            field = model_fields[key]

            # Do not put primary key into defaults/update payload.
            # We handle product_id separately during create only.
            if key == "product_id":
                continue

            value = self.cast_field_value(field, raw_value)
            payload[key] = value

        return payload

    def resolve_action_preview(self, db, old_id, sku):
        qs = Products.objects.using(db)

        existing_by_id = qs.filter(product_id=old_id).first()
        existing_by_sku = qs.filter(sku=sku).first() if sku is not None else None

        if existing_by_id and existing_by_sku and existing_by_id.pk != existing_by_sku.pk:
            return (
                "skipped",
                None,
                f"conflict: product_id={old_id} exists as pk={existing_by_id.pk}, "
                f"sku={sku} exists as pk={existing_by_sku.pk}",
            )

        if existing_by_id:
            return ("updated", existing_by_id.pk, "would update existing row by product_id")

        if existing_by_sku:
            return (
                "updated-by-sku",
                existing_by_sku.pk,
                f"would update existing row by sku={sku}; product_id remap from {old_id} to {existing_by_sku.pk}",
            )

        return ("created", old_id, "would create new row")

    def upsert_product(self, db, old_id, payload):
        qs = Products.objects.using(db)

        sku = payload.get("sku")
        existing_by_id = qs.filter(product_id=old_id).first()
        existing_by_sku = qs.filter(sku=sku).first() if sku is not None else None

        # Case 1:
        # product_id points to one record, sku points to another record.
        # This is a true data conflict, so skip safely.
        if existing_by_id and existing_by_sku and existing_by_id.pk != existing_by_sku.pk:
            note = (
                f"conflict: product_id={old_id} matches pk={existing_by_id.pk}, "
                f"sku={sku} matches pk={existing_by_sku.pk}; skipped to avoid overwriting wrong row"
            )
            return None, "skipped", note

        # Case 2:
        # Existing row found by product_id -> update it.
        if existing_by_id:
            for key, value in payload.items():
                setattr(existing_by_id, key, value)

            try:
                existing_by_id.save(using=db)
            except IntegrityError as exc:
                raise CommandError(
                    f"failed updating product_id={old_id}, sku={sku}: {exc}"
                )

            return existing_by_id, "updated", "updated existing row by product_id"

        # Case 3:
        # No row by product_id, but row exists by sku -> update that row instead.
        # This avoids duplicate unique sku inserts.
        if existing_by_sku:
            for key, value in payload.items():
                setattr(existing_by_sku, key, value)

            try:
                existing_by_sku.save(using=db)
            except IntegrityError as exc:
                raise CommandError(
                    f"failed updating existing sku={sku} for incoming product_id={old_id}: {exc}"
                )

            return (
                existing_by_sku,
                "updated-by-sku",
                f"updated existing row by sku={sku}; incoming product_id={old_id} mapped to existing pk={existing_by_sku.pk}",
            )

        # Case 4:
        # Neither exists -> create with the original product_id.
        create_data = dict(payload)
        create_data["product_id"] = old_id

        try:
            obj = qs.create(**create_data)
        except IntegrityError as exc:
            raise CommandError(
                f"failed creating product_id={old_id}, sku={sku}: {exc}"
            )

        return obj, "created", "created new row"

    def cast_field_value(self, field, raw_value):
        value = normalize_value(raw_value)
        internal_type = field.get_internal_type()

        if value is None:
            return None

        if internal_type in {"IntegerField", "BigIntegerField", "SmallIntegerField", "AutoField", "BigAutoField"}:
            return to_int(value)

        if internal_type in {"FloatField", "DecimalField"}:
            return to_float(value)

        if internal_type in {"BooleanField", "NullBooleanField"}:
            return to_bool(value)

        if internal_type in {"ForeignKey", "OneToOneField"}:
            return to_int(value)

        return value

    def reset_postgres_sequence(self, db_alias, table_name, pk_column="product_id"):
        with connections[db_alias].cursor() as cursor:
            cursor.execute(
                f"""
                SELECT setval(
                    pg_get_serial_sequence(%s, %s),
                    COALESCE((SELECT MAX({pk_column}) FROM {table_name}), 1),
                    COALESCE((SELECT MAX({pk_column}) FROM {table_name}), 1) IS NOT NULL
                )
                """,
                [table_name, pk_column],
            )

    def read_csv(self, path):
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def write_csv(self, path, headers, rows):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)