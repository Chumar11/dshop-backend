from pathlib import PurePosixPath
from urllib.parse import unquote, urlparse

from django.conf import settings
from django.core.files.storage import default_storage


def normalize_storage_name(value):
    """Return a provider-neutral object name from a key or storage URL."""
    if not value:
        return ""

    raw_value = str(value).strip()
    parsed = urlparse(raw_value)
    path = unquote(parsed.path if parsed.scheme or parsed.netloc else raw_value)
    normalized = path.replace("\\", "/").lstrip("/")

    if settings.STORAGE_PROVIDER == "local":
        media_prefix = settings.MEDIA_URL.strip("/")
        if media_prefix and normalized.startswith(f"{media_prefix}/"):
            normalized = normalized[len(media_prefix) + 1 :]
        return str(PurePosixPath(normalized))

    storage_options = settings.STORAGES["default"].get("OPTIONS", {})
    endpoint_path = urlparse(storage_options.get("endpoint_url", "")).path.strip("/")
    if endpoint_path and normalized.startswith(f"{endpoint_path}/"):
        normalized = normalized[len(endpoint_path) + 1 :]

    bucket_name = storage_options.get("bucket_name", "")
    if bucket_name and normalized.startswith(f"{bucket_name}/"):
        normalized = normalized[len(bucket_name) + 1 :]

    return str(PurePosixPath(normalized))


def storage_url(value):
    name = normalize_storage_name(value)
    return default_storage.url(name) if name else None


def delete_storage_object(value):
    name = normalize_storage_name(value)
    if not name:
        return False

    if default_storage.exists(name):
        default_storage.delete(name)
        return True
    return False
