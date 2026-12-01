"""File upload validation and storage adapters (FR-CUS-04, FR-CLM-06, ADR-18)."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Protocol

from flask import Flask

from .errors import PayloadTooLarge, UnsupportedMediaType, ValidationFailed

MAX_UPLOAD_BYTES = 5 * 1024 * 1024

_SIGNATURES: list[tuple[bytes, str]] = [
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
]
ALLOWED_MIME_TYPES = {mime for _, mime in _SIGNATURES}
EXTENSIONS = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg"}


def detect_mime(data: bytes) -> str | None:
    for signature, mime in _SIGNATURES:
        if data.startswith(signature):
            return mime
    return None


def read_validated_upload(file_storage, max_bytes: int = MAX_UPLOAD_BYTES) -> tuple[bytes, str]:
    """Read a werkzeug FileStorage, enforcing size and magic-byte type checks."""
    if file_storage is None or not getattr(file_storage, "filename", ""):
        raise ValidationFailed("A file is required.", details=[{"field": "file", "issue": "missing"}])
    data = file_storage.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise PayloadTooLarge(f"Files must be at most {max_bytes // (1024 * 1024)} MB.")
    if not data:
        raise ValidationFailed("The file is empty.", details=[{"field": "file", "issue": "empty"}])
    mime = detect_mime(data)
    if mime is None:
        raise UnsupportedMediaType("Only PDF, PNG and JPEG files are allowed.")
    return data, mime


class Storage(Protocol):
    def save(self, data: bytes, mime: str, prefix: str) -> str: ...
    def load(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValidationFailed("Invalid storage key.")
        return path

    def save(self, data: bytes, mime: str, prefix: str) -> str:
        key = f"{prefix}/{secrets.token_hex(16)}{EXTENSIONS.get(mime, '')}"
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def load(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class AzureBlobStorage:
    def __init__(self, connection_string: str, container: str):
        from azure.storage.blob import BlobServiceClient  # optional dependency

        self.container = BlobServiceClient.from_connection_string(connection_string).get_container_client(container)

    def save(self, data: bytes, mime: str, prefix: str) -> str:
        from azure.storage.blob import ContentSettings

        key = f"{prefix}/{secrets.token_hex(16)}{EXTENSIONS.get(mime, '')}"
        self.container.upload_blob(key, data, content_settings=ContentSettings(content_type=mime))
        return key

    def load(self, key: str) -> bytes:
        return self.container.download_blob(key).readall()

    def delete(self, key: str) -> None:
        self.container.delete_blob(key)


def get_storage(app: Flask) -> Storage:
    storage = app.extensions.get("insureflow_storage")
    if storage is None:
        backend = app.config.get("STORAGE_BACKEND", "local")
        if backend == "azure_blob":
            storage = AzureBlobStorage(app.config["AZURE_STORAGE_CONNECTION_STRING"], app.config["STORAGE_CONTAINER"])
        else:
            storage = LocalStorage(app.config.get("STORAGE_LOCAL_ROOT", "/data/uploads"))
        app.extensions["insureflow_storage"] = storage
    return storage
