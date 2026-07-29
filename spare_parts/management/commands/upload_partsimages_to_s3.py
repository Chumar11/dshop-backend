import csv
import os
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from spare_parts.models import PartsImages
from spare_parts.views import generate_s3_image_key


class Command(BaseCommand):
    help = (
        "Upload copied PartsImages files to S3 using the remote copy report CSV, "
        "then update local PartsImages.part_image with the returned S3 key."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--copied-media-dir",
            required=True,
            help="Local directory containing extracted files from /tmp/media_partsimages",
        )
        parser.add_argument(
            "--mapping-csv",
            required=True,
            help="Local mapping CSV, e.g. migration_results/partsimages_to_partsimages.csv",
        )
        parser.add_argument(
            "--copy-report-csv",
            required=True,
            help="Downloaded remote report CSV, e.g. media_partsimages_copy_report.csv",
        )
        parser.add_argument(
            "--result-csv",
            default=os.path.join(settings.BASE_DIR, "migration_results", "partsimages_s3_upload_results.csv"),
            help="Output CSV for upload results",
        )
        parser.add_argument(
            "--db",
            default="default",
            help="Database alias for local DB",
        )
        parser.add_argument(
            "--prefix",
            default="sparepart-files",
            help="S3 prefix passed to generate_s3_image_key",
        )
        parser.add_argument(
            "--skip-existing-s3",
            action="store_true",
            help="Skip rows whose current part_image already looks like an S3 key",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Do not upload or update DB",
        )

    def handle(self, *args, **options):
        copied_media_dir = Path(os.path.expanduser(options["copied_media_dir"])).resolve()
        mapping_csv = Path(os.path.expanduser(options["mapping_csv"])).resolve()
        copy_report_csv = Path(os.path.expanduser(options["copy_report_csv"])).resolve()
        result_csv = Path(os.path.expanduser(options["result_csv"])).resolve()

        db_alias = options["db"]
        prefix = options["prefix"]
        skip_existing_s3 = options["skip_existing_s3"]
        dry_run = options["dry_run"]

        if not copied_media_dir.exists():
            raise CommandError(f"Copied media dir not found: {copied_media_dir}")
        if not copied_media_dir.is_dir():
            raise CommandError(f"Copied media path is not a directory: {copied_media_dir}")

        if not mapping_csv.exists():
            raise CommandError(f"Mapping CSV not found: {mapping_csv}")
        if not copy_report_csv.exists():
            raise CommandError(f"Copy report CSV not found: {copy_report_csv}")

        result_csv.parent.mkdir(parents=True, exist_ok=True)

        mapping_rows = self.read_csv(mapping_csv)
        report_rows = self.read_csv(copy_report_csv)

        # old PartsImages.id -> new PartsImages.id
        old_to_new = {}
        for row in mapping_rows:
            old_id = self.to_int(row.get("old_id"))
            new_id = self.to_int(row.get("new_id"))
            if old_id is not None and new_id is not None:
                old_to_new[old_id] = new_id

        results = []
        uploaded = 0
        skipped = 0
        failed = 0

        # Valid report statuses that mean the file should exist in copied_media_dir
        eligible_statuses = {"copied", "already-copied-skipped"}

        for row in report_rows:
            old_id = self.to_int(row.get("partsimages_id"))
            part_id = self.to_int(row.get("part_id"))
            db_part_image_name = (row.get("db_part_image_name") or "").strip()
            copied_path = (row.get("copied_path") or "").strip()
            status = (row.get("status") or "").strip()

            if not old_id:
                results.append([
                    None, None, part_id, db_part_image_name, "", "", "skipped", "missing old partsimages id"
                    ])
                skipped += 1
                continue

            new_id = old_to_new.get(old_id)
            if not new_id:
                results.append([
                    old_id, None, part_id, db_part_image_name, copied_path, "", "skipped", "no new PartsImages mapping found"
                ])
                skipped += 1
                continue

            if status not in eligible_statuses:
                results.append([
                    old_id, new_id, part_id, db_part_image_name, copied_path, "", "skipped", f"report status={status}"
                ])
                skipped += 1
                continue

            filename = self.resolve_filename(copied_path, db_part_image_name)
            if not filename:
                results.append([
                    old_id, new_id, part_id, db_part_image_name, copied_path, "", "failed", "empty filename"
                ])
                failed += 1
                continue

            local_file_path = copied_media_dir / filename

            if not local_file_path.exists() or not local_file_path.is_file():
                results.append([
                    old_id, new_id, part_id, db_part_image_name, str(local_file_path), "", "failed", "local copied file not found"
                ])
                failed += 1
                continue

            try:
                with transaction.atomic(using=db_alias):
                    obj = PartsImages.objects.using(db_alias).get(pk=new_id)

                    current_value = str(obj.part_image or "")
                    if skip_existing_s3 and current_value:
                        if current_value.startswith(prefix + "/") or "amazonaws.com" in current_value:
                            results.append([
                                old_id, new_id, part_id, db_part_image_name, str(local_file_path), current_value, "skipped", "already points to S3"
                            ])
                            skipped += 1
                            continue

                    if dry_run:
                        results.append([
                            old_id, new_id, part_id, db_part_image_name, str(local_file_path), "", "dry-run", ""
                        ])
                        continue

                    with open(local_file_path, "rb") as f:
                        django_file = File(f, name=local_file_path.name)
                        upload_result = generate_s3_image_key(
                            file=django_file,
                            part_id=obj.part_id,
                            prefix=prefix,
                            generate_thumb=True,
                        )

                    s3_key = self.extract_s3_key(upload_result)

                    if not s3_key or not isinstance(s3_key, str):
                        raise ValueError(
                            f"generate_s3_image_key returned invalid value: {upload_result!r}"
                        )

                    obj.part_image = s3_key
                    obj.save(using=db_alias, update_fields=["part_image"])

                    results.append([
                        old_id, new_id, part_id, db_part_image_name, str(local_file_path), s3_key, "uploaded", ""
                    ])
                    uploaded += 1

            except PartsImages.DoesNotExist:
                results.append([
                    old_id, new_id, part_id, db_part_image_name, str(local_file_path), "", "failed", "local PartsImages row not found"
                ])
                failed += 1

            except Exception as exc:
                results.append([
                    old_id,  new_id, part_id, db_part_image_name, str(local_file_path), "", "failed",str(exc)
                ])
                failed += 1

        self.write_csv(
            result_csv,
            [
                "old_partsimages_id",
                "new_partsimages_id",
                "part_id",
                "db_part_image_name",
                "local_file_path",
                "s3_key",
                "status",
                "note",
            ],
            results,
        )

        self.stdout.write(self.style.SUCCESS(f"uploaded={uploaded}"))
        self.stdout.write(self.style.WARNING(f"skipped={skipped}"))
        self.stdout.write(self.style.WARNING(f"failed={failed}"))
        self.stdout.write(self.style.SUCCESS(f"result_csv={result_csv}"))

    def extract_s3_key(self, upload_result):
        if isinstance(upload_result, str):
            return upload_result

        if isinstance(upload_result, (tuple, list)):
            if not upload_result:
                return None
            first = upload_result[0]
            return first if isinstance(first, str) else None

        return None

    def resolve_filename(self, copied_path, db_part_image_name):
        filename = os.path.basename(copied_path) if copied_path else ""
        if filename:
            return filename
        if db_part_image_name:
            return os.path.basename(db_part_image_name)
        return ""

    def read_csv(self, path):
        with open(path, newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))

    def write_csv(self, path, headers, rows):
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)

    def to_int(self, value):
        if value in ("", None):
            return None
        return int(value)