"""Claims Service configuration (all values from environment variables)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from insureflow_common.config import base_config

SERVICE_NAME = "claims-service"

EXTRA: dict[str, Any] = {
    "POLICY_SERVICE_URL": "http://policy-service:5003",
    # Read by insureflow_common.storage.get_storage
    "STORAGE_BACKEND": "local",  # local | azure_blob
    "STORAGE_LOCAL_ROOT": "/data/uploads",
    "STORAGE_CONTAINER": "claim-documents",
    "AZURE_STORAGE_CONNECTION_STRING": None,
    "AZURE_STORAGE_ACCOUNT_URL": None,  # managed identity (AKS) when no connection string
    "MAX_DOCUMENTS_PER_CLAIM": 10,
}


def load_config(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return base_config(
        SERVICE_NAME,
        title="InsureFlow Claims Service",
        extra=EXTRA,
        required=("SERVICE_CLIENT_SECRET", "POLICY_SERVICE_URL"),
        overrides=overrides,
    )
