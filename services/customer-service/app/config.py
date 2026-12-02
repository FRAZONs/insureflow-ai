"""Customer Service configuration (all values from environment variables)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from insureflow_common.config import base_config

SERVICE_NAME = "customer-service"

EXTRA: dict[str, Any] = {
    # KYC document storage (insureflow_common.storage.get_storage).
    "STORAGE_BACKEND": "local",  # local | azure_blob
    "STORAGE_LOCAL_ROOT": "/data/uploads",
    "AZURE_STORAGE_CONNECTION_STRING": None,
    "AZURE_STORAGE_ACCOUNT_URL": None,  # managed identity (AKS) when no connection string
    "STORAGE_CONTAINER": "kyc-documents",
}


def load_config(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return base_config(
        SERVICE_NAME,
        title="InsureFlow Customer Service",
        extra=EXTRA,
        overrides=overrides,
    )
