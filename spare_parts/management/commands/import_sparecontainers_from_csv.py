import csv
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from rma.models import NewRma
from spare_parts.models import (
    SpareContainer,
    SpareContainerParts,
    SparePartFiles,
    SpareContainerFiles,
    SpecialSpareContainer,
)

User = get_user_model()


def normalize_value(value):
    if value in ("", None, "NULL", "null"):
        return None
    return value


def to_int(value):
    value = normalize_value(value)
    if value is None:
        return None
    return int(value)


def to_str(value):
    value = normalize_value(value)
    return value


class Command(BaseCommand):
    help = (
        "Import SpareContainer, SpareContainerParts, SparePartFiles, and "
        "SpareContainerFiles from old-schema CSV exports."
    )

    def add_arguments(self, parser):
        parser.add_argument("--new-db", default="default")

        parser.add_argument("--sparecontainer-csv", required=True)
        parser.add_argument("--sparecontainerparts-csv", required=True)
        parser.add_argument("--sparepartfiles-csv", required=True)
        parser.add_argument("--sparecontainerfiles-csv", required=True)

        parser.add_argument(
            "--spareparts-map-csv",
            default=os.path.join(settings.BASE_DIR, "migration_results", "spareparts_to_spareparts.csv"),
        )
        parser.add_argument(
            "--sparetemplates-map-csv",
            default=os.path.join(settings.BASE_DIR, "migration_results", "spareparts_to_sparetemplates.csv"),
        )
        parser.add_argument(
            "--sparecontainers-map-csv",
            default=os.path.join(settings.BASE_DIR, "migration_results", "sparecontainer_to_sparecontainer.csv"),
        )

        parser.add_argument(
            "--result-dir",
            default=os.path.join(settings.BASE_DIR, "migration_results"),
        )
        parser.add_argument(
            "--only",
            choices=["all", "containers", "containerparts", "sparepartfiles", "sparecontainerfiles"],
            default="all",
        )
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        new_db = options["new_db"]
        only = options["only"]
        dry_run = options["dry_run"]
        result_dir = options["result_dir"]

        os.makedirs(result_dir, exist_ok=True)

        sparecontainer_rows = self.read_csv(options["sparecontainer_csv"])
        sparecontainerparts_rows = self.read_csv(options["sparecontainerparts_csv"])
        sparepartfiles_rows = self.read_csv(options["sparepartfiles_csv"])
        sparecontainerfiles_rows = self.read_csv(options["sparecontainerfiles_csv"])

        spareparts_map = self.load_id_map(options["spareparts_map_csv"])
        sparetemplates_map = self.load_id_map(options["sparetemplates_map_csv"])

        container_result_rows = []
        containerparts_result_rows = []
        sparepartfiles_result_rows = []
        sparecontainerfiles_result_rows = []
        missing_fk_rows = []

        old_container_to_new_container = {}

        try:
            with transaction.atomic(using=new_db):
                if only in ("all", "containers"):
                    old_container_to_new_container, container_result_rows = self.import_sparecontainers(
                        new_db=new_db,
                        rows=sparecontainer_rows,
                        sparetemplates_map=sparetemplates_map,
                        missing_fk_rows=missing_fk_rows,
                        dry_run=dry_run,
                    )
                else:
                    old_container_to_new_container = self.load_id_map(options["sparecontainers_map_csv"])

                if only in ("all", "containerparts"):
                    containerparts_result_rows = self.import_sparecontainerparts(
                        new_db=new_db,
                        rows=sparecontainerparts_rows,
                        spareparts_map=spareparts_map,
                        sparetemplates_map=sparetemplates_map,
                        container_map=old_container_to_new_container,
                        missing_fk_rows=missing_fk_rows,
                        dry_run=dry_run,
                    )

                if only in ("all", "sparepartfiles"):
                    sparepartfiles_result_rows = self.import_sparepartfiles(
                        new_db=new_db,
                        rows=sparepartfiles_rows,
                        container_map=old_container_to_new_container,
                        dry_run=dry_run,
                    )

                if only in ("all", "sparecontainerfiles"):
                    special_container_map = self.rebuild_special_container_mapping_from_existing(new_db=new_db)
                    sparecontainerfiles_result_rows = self.import_sparecontainerfiles(
                        new_db=new_db,
                        rows=sparecontainerfiles_rows,
                        special_container_map=special_container_map,
                        dry_run=dry_run,
                    )

                if dry_run:
                    raise RuntimeError("dry-run rollback")

        except RuntimeError as exc:
            if "dry-run rollback" not in str(exc):
                raise

        self.write_csv(
            os.path.join(result_dir, "sparecontainer_to_sparecontainer.csv"),
            [
                "old_id",
                "new_id",
                "container_name",
                "old_part_id",
                "new_template_id",
                "status",
                "action",
                "note",
            ],
            container_result_rows,
        )

        self.write_csv(
            os.path.join(result_dir, "sparecontainerparts_to_sparecontainerparts.csv"),
            [
                "old_id",
                "new_id",
                "old_container_id",
                "new_container_id",
                "old_part_id",
                "new_part_id",
                "old_template_id",
                "new_template_id",
                "quantity",
                "quantity_requested",
                "action",
                "note",
            ],
            containerparts_result_rows,
        )

        self.write_csv(
            os.path.join(result_dir, "sparepartfiles_to_sparepartfiles.csv"),
            [
                "old_id",
                "new_id",
                "old_sparecontainer_id",
                "new_sparecontainer_id",
                "file_path",
                "action",
                "note",
            ],
            sparepartfiles_result_rows,
        )

        self.write_csv(
            os.path.join(result_dir, "sparecontainerfiles_to_sparecontainerfiles.csv"),
            [
                "old_id",
                "new_id",
                "old_special_container_id",
                "new_special_container_id",
                "file_path",
                "action",
                "note",
            ],
            sparecontainerfiles_result_rows,
        )

        self.write_csv(
            os.path.join(result_dir, "sparecontainers_missing_foreign_keys.csv"),
            ["source_table", "old_row_id", "fk_field", "old_fk_id", "action"],
            missing_fk_rows,
        )

        self.stdout.write(self.style.SUCCESS("Container import finished."))

    def import_sparecontainers(
        self,
        *,
        new_db,
        rows,
        sparetemplates_map,
        missing_fk_rows,
        dry_run=False,
    ):
        old_container_to_new_container = {}
        result_rows = []

        for row in rows:
            old_id = to_int(row.get("id"))
            old_part_id = to_int(row.get("part_id"))

            created_user_id = self.safe_fk(
                model=User,
                pk=to_int(row.get("created_user_id")),
                using=new_db,
                source_table="spare_parts_sparecontainer",
                old_row_id=old_id,
                fk_field="created_user_id",
                missing_fk_rows=missing_fk_rows,
            )

            last_updated_by_id = self.safe_fk(
                model=User,
                pk=to_int(row.get("last_updated_by_id")),
                using=new_db,
                source_table="spare_parts_sparecontainer",
                old_row_id=old_id,
                fk_field="last_updated_by_id",
                missing_fk_rows=missing_fk_rows,
            )

            rma_id = self.safe_fk(
                model=NewRma,
                pk=to_int(row.get("rma_id")),
                using=new_db,
                source_table="spare_parts_sparecontainer",
                old_row_id=old_id,
                fk_field="rma_id",
                missing_fk_rows=missing_fk_rows,
            )

            new_template_id = None
            note = ""

            if old_part_id is not None:
                new_template_id = sparetemplates_map.get(old_part_id)
                if not new_template_id:
                    missing_fk_rows.append([
                        "spare_parts_sparecontainer",
                        old_id,
                        "part_id->template_id",
                        old_part_id,
                        "missing in SpareTemplates mapping, set to NULL",
                    ])
                    note = "template mapping missing"

            payload = {
                "status": to_str(row.get("status")) or "Requested",
                "container_name": to_str(row.get("container_name")),
                "comments": to_str(row.get("comments")),
                "quantity_requested": to_int(row.get("quantity_requested")),
                "location": to_str(row.get("location")),
                "date_created": normalize_value(row.get("date_created")),
                "date_resolved": normalize_value(row.get("date_resolved")),
                "date_closed": normalize_value(row.get("date_closed")),
                "created_user_id": created_user_id,
                "last_updated_by_id": last_updated_by_id,
                "template_id": new_template_id,
                "rma_id": rma_id,
                "part_number": to_str(row.get("part_number")),
                "warehouse": to_str(row.get("warehouse")) or "brisbane",
            }

            lookup = {
                "container_name": payload["container_name"],
                "date_created": payload["date_created"],
                "created_user_id": payload["created_user_id"],
            }

            if dry_run:
                new_id = None
                action = "dry-run"
            else:
                obj, action = self.upsert_sparecontainer(new_db, lookup, payload)
                new_id = obj.pk
                old_container_to_new_container[old_id] = new_id

            result_rows.append([
                old_id,
                new_id,
                payload["container_name"],
                old_part_id,
                new_template_id,
                payload["status"],
                action,
                note,
            ])

        return old_container_to_new_container, result_rows

    def import_sparecontainerparts(
        self,
        *,
        new_db,
        rows,
        spareparts_map,
        sparetemplates_map,
        container_map,
        missing_fk_rows,
        dry_run=False,
    ):
        result_rows = []

        for row in rows:
            old_id = to_int(row.get("id"))
            old_part_id = to_int(row.get("part_id"))
            old_container_id = to_int(row.get("container_id"))
            old_template_id = to_int(row.get("template_id"))

            new_part_id = spareparts_map.get(old_part_id)
            new_template_id = sparetemplates_map.get(old_template_id)
            new_container_id = container_map.get(old_container_id)

            if old_part_id is None:
                missing_fk_rows.append([
                    "spare_parts_sparecontainerparts",
                    old_id,
                    "part_id",
                    old_part_id,
                    "empty old part_id, skipped",
                ])
                result_rows.append([
                    old_id,
                    None,
                    old_container_id,
                    new_container_id,
                    old_part_id,
                    None,
                    old_template_id,
                    new_template_id,
                    to_int(row.get("quantity")),
                    to_int(row.get("quantity_requested")),
                    "skipped",
                    "empty part_id",
                ])
                continue

            if not new_part_id:
                missing_fk_rows.append([
                    "spare_parts_sparecontainerparts",
                    old_id,
                    "part_id",
                    old_part_id,
                    "missing in SpareParts mapping, skipped",
                ])
                result_rows.append([
                    old_id,
                    None,
                    old_container_id,
                    new_container_id,
                    old_part_id,
                    None,
                    old_template_id,
                    new_template_id,
                    to_int(row.get("quantity")),
                    to_int(row.get("quantity_requested")),
                    "skipped",
                    "part mapping missing",
                ])
                continue

            if old_container_id is not None and not new_container_id:
                missing_fk_rows.append([
                    "spare_parts_sparecontainerparts",
                    old_id,
                    "container_id",
                    old_container_id,
                    "missing in SpareContainer mapping, skipped",
                ])
                result_rows.append([
                    old_id,
                    None,
                    old_container_id,
                    None,
                    old_part_id,
                    new_part_id,
                    old_template_id,
                    new_template_id,
                    to_int(row.get("quantity")),
                    to_int(row.get("quantity_requested")),
                    "skipped",
                    "container mapping missing",
                ])
                continue

            note = ""
            if old_template_id is not None and not new_template_id:
                missing_fk_rows.append([
                    "spare_parts_sparecontainerparts",
                    old_id,
                    "template_id",
                    old_template_id,
                    "missing in SpareTemplates mapping, set to NULL",
                ])
                note = "template mapping missing"

            payload = {
                "part_id": new_part_id,
                "container_id": new_container_id,
                "template_id": new_template_id,
                "quantity": to_int(row.get("quantity")),
                "quantity_requested": to_int(row.get("quantity_requested")),
            }

            if dry_run:
                new_id = None
                action = "dry-run"
            else:
                obj, action = self.upsert_sparecontainerpart(new_db, payload)
                new_id = obj.pk

            result_rows.append([
                old_id,
                new_id,
                old_container_id,
                new_container_id,
                old_part_id,
                new_part_id,
                old_template_id,
                new_template_id,
                payload["quantity"],
                payload["quantity_requested"],
                action,
                note,
            ])

        return result_rows

    def import_sparepartfiles(
        self,
        *,
        new_db,
        rows,
        container_map,
        dry_run=False,
    ):
        result_rows = []

        for row in rows:
            old_id = to_int(row.get("id"))
            old_sparecontainer_id = to_int(row.get("sparecontainer_id_id") or row.get("sparecontainer_id"))
            new_sparecontainer_id = container_map.get(old_sparecontainer_id)
            file_path = to_str(row.get("images"))

            if not new_sparecontainer_id:
                result_rows.append([
                    old_id,
                    None,
                    old_sparecontainer_id,
                    None,
                    file_path,
                    "skipped",
                    "container mapping missing",
                ])
                continue

            if dry_run:
                result_rows.append([
                    old_id,
                    None,
                    old_sparecontainer_id,
                    new_sparecontainer_id,
                    file_path,
                    "dry-run",
                    "",
                ])
                continue

            existing = SparePartFiles.objects.using(new_db).filter(
                sparecontainer_id_id=new_sparecontainer_id,
                images=file_path,
            ).first()

            if existing:
                result_rows.append([
                    old_id,
                    existing.pk,
                    old_sparecontainer_id,
                    new_sparecontainer_id,
                    file_path,
                    "existing",
                    "",
                ])
                continue

            obj = SparePartFiles.objects.using(new_db).create(
                sparecontainer_id_id=new_sparecontainer_id,
                images=file_path,
            )

            result_rows.append([
                old_id,
                obj.pk,
                old_sparecontainer_id,
                new_sparecontainer_id,
                file_path,
                "created",
                "",
            ])

        return result_rows

    def import_sparecontainerfiles(
        self,
        *,
        new_db,
        rows,
        special_container_map,
        dry_run=False,
    ):
        result_rows = []

        for row in rows:
            old_id = to_int(row.get("id"))
            old_special_container_id = to_int(row.get("sparecontainer_id_id") or row.get("sparecontainer_id"))
            new_special_container_id = special_container_map.get(old_special_container_id)
            file_path = to_str(row.get("images"))

            if not new_special_container_id:
                result_rows.append([
                    old_id,
                    None,
                    old_special_container_id,
                    None,
                    file_path,
                    "skipped",
                    "special container mapping missing",
                ])
                continue

            if dry_run:
                result_rows.append([
                    old_id,
                    None,
                    old_special_container_id,
                    new_special_container_id,
                    file_path,
                    "dry-run",
                    "",
                ])
                continue

            existing = SpareContainerFiles.objects.using(new_db).filter(
                sparecontainer_id_id=new_special_container_id,
                images=file_path,
            ).first()

            if existing:
                result_rows.append([
                    old_id,
                    existing.pk,
                    old_special_container_id,
                    new_special_container_id,
                    file_path,
                    "existing",
                    "",
                ])
                continue

            obj = SpareContainerFiles.objects.using(new_db).create(
                sparecontainer_id_id=new_special_container_id,
                images=file_path,
            )

            result_rows.append([
                old_id,
                obj.pk,
                old_special_container_id,
                new_special_container_id,
                file_path,
                "created",
                "",
            ])

        return result_rows

    def upsert_sparecontainer(self, new_db, lookup, payload):
        obj = SpareContainer.objects.using(new_db).filter(**lookup).first()
        if obj:
            for field, value in payload.items():
                setattr(obj, field, value)
            obj.save(using=new_db)
            return obj, "updated"

        obj = SpareContainer.objects.using(new_db).create(**payload)
        return obj, "created"

    def upsert_sparecontainerpart(self, new_db, payload):
        lookup = {
            "part_id": payload["part_id"],
            "container_id": payload["container_id"],
            "template_id": payload["template_id"],
        }

        obj = SpareContainerParts.objects.using(new_db).filter(**lookup).first()
        if obj:
            changed = False

            if obj.quantity != payload["quantity"]:
                obj.quantity = payload["quantity"]
                changed = True

            if obj.quantity_requested != payload["quantity_requested"]:
                obj.quantity_requested = payload["quantity_requested"]
                changed = True

            if changed:
                obj.save(using=new_db)
                return obj, "updated"

            return obj, "existing"

        obj = SpareContainerParts.objects.using(new_db).create(**payload)
        return obj, "created"

    def rebuild_special_container_mapping_from_existing(self, *, new_db):
        mapping = {}
        for obj in SpecialSpareContainer.objects.using(new_db).all().only("id"):
            mapping[obj.id] = obj.id
        return mapping

    def safe_fk(self, *, model, pk, using, source_table, old_row_id, fk_field, missing_fk_rows):
        if pk is None:
            return None

        if model.objects.using(using).filter(pk=pk).exists():
            return pk

        missing_fk_rows.append([
            source_table,
            old_row_id,
            fk_field,
            pk,
            "missing in local DB, set to NULL",
        ])
        return None

    def load_id_map(self, path, old_key="old_id", new_key="new_id"):
        if not os.path.exists(path):
            raise CommandError(f"Mapping CSV not found: {path}")

        mapping = {}
        rows = self.read_csv(path)
        for row in rows:
            old_id = to_int(row.get(old_key))
            new_id = to_int(row.get(new_key))
            if old_id is not None and new_id is not None:
                mapping[old_id] = new_id
        return mapping

    def read_csv(self, path):
        if not os.path.exists(path):
            raise CommandError(f"CSV file not found: {path}")
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def write_csv(self, path, headers, rows):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)
        self.stdout.write(self.style.SUCCESS(f"Wrote CSV: {path}"))