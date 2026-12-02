"""File upload validation and storage adapters (FR-CUS-04, FR-CLM-06, ADR-18, ADR-20)."""

from __future__ import annotations

import logging
import secrets
from pathlib import Path
from typing import Protocol

from flask import Flask

from .errors import DependencyUnavailable, PayloadTooLarge, UnsupportedMediaType, ValidationFailed

log = logging.getLogger(__name__)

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
    """Azure Blob Storage adapter (ADR-18, ADR-20).

    Authenticates with a connection string (local compose) or, when only ``account_url`` is given,
    with ``DefaultAzureCredential`` (managed identity on AKS). Blobs are private: keys are random
    and documents are only ever streamed back through the owning service's authorized endpoint.
    Missing blobs raise ``FileNotFoundError`` (the same contract as ``LocalStorage``); other Azure
    failures become ``DependencyUnavailable`` (503) and never leak SDK details.
    """

    def __init__(
        self,
        container: str,
        *,
        connection_string: str | None = None,
        account_url: str | None = None,
        container_client=None,
    ):
        if container_client is None:
            from azure.storage.blob import BlobServiceClient  # optional dependency: insureflow-common[azure]

            if connection_string:
                service = BlobServiceClient.from_connection_string(connection_string)
            elif account_url:
                from azure.identity import DefaultAzureCredential

                service = BlobServiceClient(account_url=account_url, credential=DefaultAzureCredential())
            else:
                raise ValueError("Azure Blob storage needs a connection string or an account URL.")
            container_client = service.get_container_client(container)
        self.container = container_client
        self._ensured = False

    @staticmethod
    def _errors():
        from azure.core.exceptions import AzureError, ResourceExistsError, ResourceNotFoundError

        return AzureError, ResourceExistsError, ResourceNotFoundError

    def _unavailable(self, exc: Exception) -> DependencyUnavailable:
        log.warning("azure blob storage error", extra={"error": type(exc).__name__})
        return DependencyUnavailable("Document storage is temporarily unavailable.")

    def _ensure_container(self) -> None:
        if self._ensured:
            return
        azure_error, exists_error, _ = self._errors()
        try:
            self.container.create_container()
        except exists_error:
            pass
        except azure_error as exc:
            raise self._unavailable(exc) from exc
        self._ensured = True

    def save(self, data: bytes, mime: str, prefix: str) -> str:
        from azure.storage.blob import ContentSettings

        azure_error, _, _ = self._errors()
        self._ensure_container()
        key = f"{prefix}/{secrets.token_hex(16)}{EXTENSIONS.get(mime, '')}"
        try:
            self.container.upload_blob(key, data, overwrite=False, content_settings=ContentSettings(content_type=mime))
        except azure_error as exc:
            raise self._unavailable(exc) from exc
        return key

    def load(self, key: str) -> bytes:
        azure_error, _, not_found = self._errors()
        try:
            return self.container.download_blob(key).readall()
        except not_found as exc:
            raise FileNotFoundError(key) from exc
        except azure_error as exc:
            raise self._unavailable(exc) from exc

    def delete(self, key: str) -> None:
        azure_error, _, not_found = self._errors()
        try:
            self.container.delete_blob(key)
        except not_found:
            pass
        except azure_error as exc:
            raise self._unavailable(exc) from exc


def get_storage(app: Flask) -> Storage:
    storage = app.extensions.get("insureflow_storage")
    if storage is None:
        backend = app.config.get("STORAGE_BACKEND", "local")
        if backend == "azure_blob":
            storage = AzureBlobStorage(
                app.config["STORAGE_CONTAINER"],
                connection_string=app.config.get("AZURE_STORAGE_CONNECTION_STRING") or None,
                account_url=app.config.get("AZURE_STORAGE_ACCOUNT_URL") or None,
            )
        else:
            storage = LocalStorage(app.config.get("STORAGE_LOCAL_ROOT", "/data/uploads"))
        app.extensions["insureflow_storage"] = storage
    return storage
