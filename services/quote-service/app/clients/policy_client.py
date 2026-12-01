"""Policy Service client: product bounds with a 5-minute in-memory cache (ARCHITECTURE §4.1)."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from flask import current_app

from insureflow_common.errors import BusinessRuleViolation, DependencyUnavailable

from . import peer

log = logging.getLogger(__name__)


class ProductCache:
    """Thread-safe TTL cache. Stale entries are kept as a fallback when the peer is down."""

    def __init__(self, ttl_seconds: float, clock: Callable[[], float] = time.monotonic):
        self.ttl = ttl_seconds
        self.clock = clock
        self._entries: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    def get(self, code: str, *, allow_stale: bool = False) -> dict[str, Any] | None:
        with self._lock:
            entry = self._entries.get(code)
        if entry is None:
            return None
        fetched_at, product = entry
        if allow_stale or self.clock() - fetched_at < self.ttl:
            return product
        return None

    def put(self, code: str, product: dict[str, Any]) -> None:
        with self._lock:
            self._entries[code] = (self.clock(), product)


def _cache() -> ProductCache:
    cache = current_app.extensions.get("quote_product_cache")
    if cache is None:
        cache = ProductCache(current_app.config["PRODUCT_CACHE_TTL_SECONDS"])
        current_app.extensions["quote_product_cache"] = cache
    return cache


def _not_available(code: str) -> BusinessRuleViolation:
    return BusinessRuleViolation(
        f"Product {code} is not available for quotation.",
        code="PRODUCT_NOT_AVAILABLE",
        details=[{"field": "product_code", "issue": "unknown or inactive product"}],
    )


def get_product(code: str) -> dict[str, Any]:
    """Return the product (contract shape). 422 if unknown/inactive, 503 if down and not cached."""
    cache = _cache()
    product = cache.get(code)
    if product is None:
        client = peer("policy", "policy service", "POLICY_SERVICE_URL")
        try:
            response = client.get(f"/internal/products/{code}")
        except DependencyUnavailable:
            product = cache.get(code, allow_stale=True)
            if product is None:
                raise
            log.warning("serving stale product from cache", extra={"product_code": code})
        else:
            if response.status_code == 404:
                raise _not_available(code)
            if response.status_code != 200:
                log.error("unexpected policy-service status", extra={"status": response.status_code})
                raise DependencyUnavailable("The policy service returned an unexpected response.")
            product = response.json()
            cache.put(code, product)
    if not product.get("is_active", False):
        raise _not_available(code)
    return product
