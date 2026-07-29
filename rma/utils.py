from pathlib import PurePosixPath

from django.core.files.storage import default_storage

from dshopdash.storage_utils import delete_storage_object, normalize_storage_name


STORAGE_PREFIXES = {
    "rmaimages": "rmaimages",
    "warehouseimages": "warehouseimages",
    "customerimages": "customerimages",
    "qaimages": "qaimages",
    "officeimages": "officeimages",
    "sparepartsfiles": "spare-files",
    "sparecontainerfiles": "spare-container-file",
}


def _storage_prefix(image_type):
    try:
        return STORAGE_PREFIXES[image_type]
    except KeyError as exc:
        raise ValueError(f"Invalid image_type: {image_type}") from exc


def _safe_filename(name):
    return PurePosixPath(str(name).replace("\\", "/")).name


def handle_uploaded_file(name, f, image_type, request):
    prefix = _storage_prefix(image_type)
    storage_name = f"{prefix}/{_safe_filename(name)}"
    return default_storage.save(storage_name, f)


def handle_file_delete(image_type, file_name_list):
    prefix = _storage_prefix(image_type)

    for file_name in file_name_list:
        if not file_name:
            continue

        normalized_name = normalize_storage_name(file_name)
        if "/" not in normalized_name:
            normalized_name = f"{prefix}/{normalized_name}"
        delete_storage_object(normalized_name)


def handle_component_file_delete(image_type, file_name_list):
    for file_name in file_name_list:
        if file_name:
            delete_storage_object(file_name)
