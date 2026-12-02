"""ADR-20: Azure Blob Storage adapter (insureflow_common.storage) against a fake container client.

No network: the adapter accepts an injected container client, and the fake raises the real
azure-core exception types so error translation is exercised exactly as in production.
"""

from __future__ import annotations

import pytest
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError, ServiceRequestError

from insureflow_common.config import base_config
from insureflow_common.errors import DependencyUnavailable
from insureflow_common.storage import AzureBlobStorage

PDF = b"%PDF-1.7 test"


class FakeContainer:
    def __init__(self, *, exists: bool = False, fail: Exception | None = None):
        self.blobs: dict[str, tuple[bytes, str]] = {}
        self.exists, self.fail, self.create_calls = exists, fail, 0

    def create_container(self):
        self.create_calls += 1
        if self.fail:
            raise self.fail
        if self.exists:
            raise ResourceExistsError("exists")
        self.exists = True

    def upload_blob(self, name, data, overwrite, content_settings):
        if self.fail:
            raise self.fail
        assert overwrite is False
        if name in self.blobs:
            raise ResourceExistsError("blob exists")
        self.blobs[name] = (data, content_settings.content_type)

    def download_blob(self, name):
        if self.fail:
            raise self.fail
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        data = self.blobs[name][0]
        return type("Downloader", (), {"readall": lambda _self: data})()

    def delete_blob(self, name):
        if self.fail:
            raise self.fail
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        del self.blobs[name]


def test_save_load_delete_round_trip_with_random_keys_and_content_type():
    """ADR-20: random key under the prefix, MIME stored, container created once."""
    fake = FakeContainer()
    store = AzureBlobStorage("kyc-documents", container_client=fake)
    key1 = store.save(PDF, "application/pdf", "customers/abc")
    key2 = store.save(PDF, "application/pdf", "customers/abc")
    assert key1 != key2 and key1.startswith("customers/abc/") and key1.endswith(".pdf")
    assert fake.blobs[key1] == (PDF, "application/pdf") and fake.create_calls == 1
    assert store.load(key1) == PDF
    store.delete(key1)
    store.delete(key1)  # deleting a missing blob is a no-op, like LocalStorage(missing_ok=True)
    assert key1 not in fake.blobs


def test_existing_container_is_accepted():
    store = AzureBlobStorage("c", container_client=FakeContainer(exists=True))
    assert store.save(PDF, "application/pdf", "p")


def test_missing_blob_raises_file_not_found_like_local_storage():
    """Callers map FileNotFoundError to 404 DOCUMENT_NOT_FOUND."""
    with pytest.raises(FileNotFoundError):
        AzureBlobStorage("c", container_client=FakeContainer()).load("customers/x/none.pdf")


@pytest.mark.parametrize("op", ["save", "load", "delete"])
def test_azure_outage_becomes_503_without_sdk_details(op):
    """skill.md §13: dependency failures are DependencyUnavailable (503 + Retry-After)."""
    store = AzureBlobStorage("c", container_client=FakeContainer(fail=ServiceRequestError("dns failure x.blob")))
    store._ensured = op != "save"
    with pytest.raises(DependencyUnavailable) as info:
        if op == "save":
            store.save(PDF, "application/pdf", "p")
        elif op == "load":
            store.load("p/k.pdf")
        else:
            store.delete("p/k.pdf")
    assert info.value.status == 503 and "blob" not in str(info.value.message).lower()


def test_constructor_requires_credentials():
    with pytest.raises(ValueError):
        AzureBlobStorage("c")


def _cfg(monkeypatch, **env):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@h/db")
    monkeypatch.setenv("JWKS_URL", "http://jwks")
    for k in ("STORAGE_BACKEND", "AZURE_STORAGE_CONNECTION_STRING", "AZURE_STORAGE_ACCOUNT_URL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    extra = {"STORAGE_BACKEND": "local", "AZURE_STORAGE_CONNECTION_STRING": None, "AZURE_STORAGE_ACCOUNT_URL": None}
    return base_config("customer-service", title="t", extra=extra)


def test_azure_backend_without_credentials_fails_fast(monkeypatch):
    """skill.md §9: fail fast at startup on missing required configuration."""
    with pytest.raises(RuntimeError, match="AZURE_STORAGE_CONNECTION_STRING or AZURE_STORAGE_ACCOUNT_URL"):
        _cfg(monkeypatch, STORAGE_BACKEND="azure_blob")
    with pytest.raises(RuntimeError, match="STORAGE_BACKEND"):
        _cfg(monkeypatch, STORAGE_BACKEND="s3")
    assert _cfg(monkeypatch, STORAGE_BACKEND="azure_blob", AZURE_STORAGE_ACCOUNT_URL="https://a.blob.core.windows.net")
    assert _cfg(monkeypatch)["STORAGE_BACKEND"] == "local"
