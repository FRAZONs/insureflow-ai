"""Gateway executor: fixed allow-list, fixed base URL, user bearer token, timeouts, GET-only retries, breaker.

FR-AI-02/05. It never uses SERVICE tokens and never reaches ``/internal/*``.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

import pybreaker
import requests

from .types import ExecResult

log = logging.getLogger(__name__)

# (method, path template). ``{id}`` matches a single safe path segment.
ALLOWED_ENDPOINTS: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/products"),
        ("POST", "/api/quotes"),
        ("POST", "/api/quotes/compare"),
        # Only reached from the confirmed start_policy_application action (accepting is part of applying).
        ("POST", "/api/quotes/{id}/accept"),
        ("GET", "/api/customers/{id}"),
        ("GET", "/api/policies"),
        ("POST", "/api/policies"),
        ("GET", "/api/claims/{id}"),
        ("GET", "/api/claims/customer/{id}"),
        ("POST", "/api/claims"),
        ("GET", "/api/payments/customer/{id}"),
    }
)
_SEGMENT = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_RETRY_STATUSES = {502, 503, 504}


class _Upstream5xx(Exception):
    def __init__(self, response: requests.Response):
        super().__init__(f"upstream {response.status_code}")
        self.response = response


def _error_from(response: requests.Response) -> ExecResult:
    code, message, details = None, None, []
    try:
        err = (response.json() or {}).get("error") or {}
        code, message, details = err.get("code"), err.get("message"), err.get("details") or []
    except (ValueError, AttributeError):
        pass
    return ExecResult(
        response.status_code,
        error_code=code or f"HTTP_{response.status_code}",
        error_message=message or f"The service returned status {response.status_code}.",
        details=details if isinstance(details, list) else [],
    )


class Executor:
    def __init__(
        self,
        gateway_url: str,
        *,
        connect_timeout: float = 2.0,
        read_timeout: float = 8.0,
        retries: int = 2,
        retry_backoff: float = 0.2,
        breaker_fail_max: int = 5,
        breaker_reset_timeout: int = 30,
    ):
        self.base_url = gateway_url.rstrip("/")
        self.timeout = (connect_timeout, read_timeout)
        self.retries = retries
        self.retry_backoff = retry_backoff
        self.breaker = pybreaker.CircuitBreaker(
            fail_max=breaker_fail_max, reset_timeout=breaker_reset_timeout, name="gateway"
        )
        self._session = requests.Session()

    @staticmethod
    def resolve(method: str, template: str, path_params: dict[str, str] | None) -> str | None:
        """Return the concrete path, or None if the (method, template, params) is not allowed."""
        if (method.upper(), template) not in ALLOWED_ENDPOINTS:
            return None
        path = template
        params = path_params or {}
        for name in re.findall(r"\{(\w+)\}", template):
            value = str(params.get(name, ""))
            if not _SEGMENT.match(value):
                return None
            path = path.replace("{" + name + "}", value)
        return path

    def request(
        self,
        method: str,
        template: str,
        token: str,
        *,
        path_params: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json: Any = None,
        request_id: str | None = None,
    ) -> ExecResult:
        method = method.upper()
        path = self.resolve(method, template, path_params)
        if path is None:
            log.warning("executor refused request", extra={"method": method, "template": template})
            return ExecResult(None, error_code="ENDPOINT_NOT_ALLOWED", error_message="This request is not permitted.")
        headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
        if request_id:
            headers["X-Request-ID"] = request_id
        attempts = 1 + (self.retries if method == "GET" else 0)

        def _once() -> requests.Response:
            resp = self._session.request(
                method, self.base_url + path, params=params, json=json, headers=headers, timeout=self.timeout
            )
            if resp.status_code >= 500:
                raise _Upstream5xx(resp)
            return resp

        def _with_retries() -> requests.Response:
            last: Exception | None = None
            for attempt in range(attempts):
                try:
                    return _once()
                except (requests.ConnectionError, requests.Timeout) as exc:
                    last = exc
                except _Upstream5xx as exc:
                    last = exc
                    if exc.response.status_code not in _RETRY_STATUSES:
                        raise
                if attempt + 1 < attempts and self.retry_backoff:
                    time.sleep(self.retry_backoff * (attempt + 1))
            assert last is not None
            raise last

        try:
            response = self.breaker.call(_with_retries)
        except pybreaker.CircuitBreakerError:
            return ExecResult(
                503, error_code="SERVICE_UNAVAILABLE", error_message="The service is temporarily unavailable."
            )
        except _Upstream5xx as exc:
            result = _error_from(exc.response)
            result.error_code = result.error_code or "SERVICE_ERROR"
            return result
        except (requests.ConnectionError, requests.Timeout):
            return ExecResult(
                None, error_code="SERVICE_UNAVAILABLE", error_message="The service is temporarily unavailable."
            )
        except requests.RequestException:
            return ExecResult(None, error_code="SERVICE_ERROR", error_message="The request could not be completed.")
        if response.status_code >= 400:
            return _error_from(response)
        try:
            data = response.json() if response.content else None
        except ValueError:
            data = None
        return ExecResult(response.status_code, data=data)
