"""Resilient service-to-service HTTP client (ARCHITECTURE.md §4.1, ADR-11, NFR-05).

Timeouts are always explicit. GETs (and requests flagged idempotent) are retried on
connection errors and 502/503/504. A circuit breaker opens after repeated failures.
All transport failures surface as ``DependencyUnavailable`` (HTTP 503).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import pybreaker
import requests
from flask import Flask, g, has_request_context
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .errors import DependencyUnavailable

log = logging.getLogger(__name__)

TokenProvider = Callable[[], str]


class _UpstreamServerError(Exception):
    def __init__(self, response: requests.Response):
        super().__init__(f"upstream returned {response.status_code}")
        self.response = response


class ServiceClient:
    def __init__(
        self,
        name: str,
        base_url: str,
        *,
        token_provider: TokenProvider | None = None,
        connect_timeout: float = 2.0,
        read_timeout: float = 5.0,
        retries: int = 2,
        breaker_fail_max: int = 5,
        breaker_reset_timeout: int = 30,
    ):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.token_provider = token_provider
        self.timeout = (connect_timeout, read_timeout)
        self.breaker = pybreaker.CircuitBreaker(
            fail_max=breaker_fail_max, reset_timeout=breaker_reset_timeout, name=name
        )
        retry = Retry(
            total=retries,
            connect=retries,
            read=retries,
            status=retries,
            backoff_factor=0.2,
            backoff_jitter=0.1,
            status_forcelist=(502, 503, 504),
            allowed_methods=frozenset({"GET", "HEAD"}),
            raise_on_status=False,
            respect_retry_after_header=False,
        )
        self._retrying = requests.Session()
        self._retrying.mount("http://", HTTPAdapter(max_retries=retry))
        self._retrying.mount("https://", HTTPAdapter(max_retries=retry))
        self._single = requests.Session()
        self._single.mount("http://", HTTPAdapter(max_retries=0))
        self._single.mount("https://", HTTPAdapter(max_retries=0))

    def _headers(self, extra: dict[str, str] | None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if has_request_context() and getattr(g, "request_id", None):
            headers["X-Request-ID"] = g.request_id
        if self.token_provider is not None:
            headers["Authorization"] = f"Bearer {self.token_provider()}"
        headers.update(extra or {})
        return headers

    def request(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        idempotent: bool | None = None,
    ) -> requests.Response:
        """Perform a request. Returns the response for any status < 500."""
        method = method.upper()
        retryable = idempotent if idempotent is not None else method in {"GET", "HEAD"}
        session = self._retrying if retryable else self._single
        url = f"{self.base_url}{path}"

        def _call() -> requests.Response:
            response = session.request(
                method, url, json=json, params=params, headers=self._headers(headers), timeout=self.timeout
            )
            if response.status_code >= 500:
                raise _UpstreamServerError(response)
            return response

        try:
            return self.breaker.call(_call)
        except pybreaker.CircuitBreakerError as exc:
            log.warning("circuit open", extra={"dependency": self.name})
            raise DependencyUnavailable(f"The {self.name} is temporarily unavailable.") from exc
        except (requests.Timeout, requests.ConnectionError, _UpstreamServerError) as exc:
            log.warning("dependency call failed", extra={"dependency": self.name, "error": str(exc)})
            raise DependencyUnavailable(f"The {self.name} is temporarily unavailable.") from exc

    def get(self, path: str, **kwargs: Any) -> requests.Response:
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs: Any) -> requests.Response:
        return self.request("POST", path, **kwargs)


class ServiceTokenProvider:
    """Fetches and caches a SERVICE token from the Identity Service (client credentials)."""

    def __init__(self, identity_url: str, client_id: str, client_secret: str, timeout: tuple[float, float] = (2, 5)):
        self.identity_url = identity_url.rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout = timeout
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = threading.Lock()

    def __call__(self) -> str:
        with self._lock:
            if self._token and time.time() < self._expires_at - 60:
                return self._token
            try:
                resp = requests.post(
                    f"{self.identity_url}/internal/auth/token",
                    json={"client_id": self.client_id, "client_secret": self.client_secret},
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                raise DependencyUnavailable("The identity service is temporarily unavailable.") from exc
            if resp.status_code != 200:
                log.error("service token request failed", extra={"status": resp.status_code})
                raise DependencyUnavailable("Could not obtain a service token.")
            body = resp.json()
            self._token = body["access_token"]
            self._expires_at = time.time() + int(body.get("expires_in", 300))
            return self._token


def build_service_client(app: Flask, name: str, url_config_key: str) -> ServiceClient:
    """Create a ServiceClient for a peer, authenticated with this service's SERVICE token."""
    if app.config.get("TESTING"):
        token_provider: TokenProvider = lambda: "test-service-token"  # noqa: E731
    else:
        provider = app.extensions.get("insureflow_service_token")
        if provider is None:
            provider = ServiceTokenProvider(
                app.config["IDENTITY_SERVICE_URL"],
                app.config["SERVICE_CLIENT_ID"],
                app.config.get("SERVICE_CLIENT_SECRET") or "",
                timeout=(app.config["HTTP_CONNECT_TIMEOUT"], app.config["HTTP_READ_TIMEOUT"]),
            )
            app.extensions["insureflow_service_token"] = provider
        token_provider = provider
    return ServiceClient(
        name,
        app.config[url_config_key],
        token_provider=token_provider,
        connect_timeout=app.config["HTTP_CONNECT_TIMEOUT"],
        read_timeout=app.config["HTTP_READ_TIMEOUT"],
    )
