"""Health endpoints and Prometheus metrics (NFR-09)."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

from flask import Blueprint, Flask, Response, current_app, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest
from sqlalchemy import text

from .auth import public

ReadinessCheck = Callable[[], tuple[bool, str]]


def _db_check(db) -> tuple[bool, str]:
    try:
        db.session.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:  # noqa: BLE001 - readiness must never raise
        return False, type(exc).__name__


def _migrations_check(db) -> tuple[bool, str]:
    try:
        from alembic.script import ScriptDirectory

        directory = current_app.extensions["migrate"].directory
        heads = set(ScriptDirectory(str(Path(directory))).get_heads())
        current = {row[0] for row in db.session.execute(text("SELECT version_num FROM alembic_version"))}
        return (current == heads), (
            "at head" if current == heads else f"current={sorted(current)} heads={sorted(heads)}"
        )
    except Exception as exc:  # noqa: BLE001
        return False, type(exc).__name__


def health_blueprint(db=None, extra_checks: dict[str, ReadinessCheck] | None = None) -> Blueprint:
    bp = Blueprint("health", __name__)

    @bp.get("/health/live")
    @public
    def live():
        return jsonify(status="ok", service=current_app.config.get("SERVICE_NAME"))

    @bp.get("/health/ready")
    @public
    def ready():
        checks: dict[str, dict[str, object]] = {}
        if db is not None:
            ok, detail = _db_check(db)
            checks["database"] = {"ok": ok, "detail": detail}
            if ok and "migrate" in current_app.extensions:
                ok, detail = _migrations_check(db)
                checks["migrations"] = {"ok": ok, "detail": detail}
        for name, check in (extra_checks or {}).items():
            ok, detail = check()
            checks[name] = {"ok": ok, "detail": detail}
        healthy = all(c["ok"] for c in checks.values())
        return jsonify(status="ok" if healthy else "unavailable", checks=checks), (200 if healthy else 503)

    return bp


def init_metrics(app: Flask) -> None:
    """Request count and latency per endpoint, exposed on /metrics (internal only; the gateway blocks it).

    Under gunicorn each worker process has its own counters. When ``PROMETHEUS_MULTIPROC_DIR`` is set
    (docker compose sets it, and clears the directory before gunicorn starts), values are kept in files
    there and /metrics sums every worker, so a scrape reflects the whole service, not one worker.
    """
    multiproc_dir = os.getenv("PROMETHEUS_MULTIPROC_DIR")
    if multiproc_dir:
        os.makedirs(multiproc_dir, exist_ok=True)
    registry = CollectorRegistry()
    requests_total = Counter(
        "http_requests_total", "HTTP requests", ["method", "endpoint", "status"], registry=registry
    )
    latency = Histogram(
        "http_request_duration_seconds", "HTTP request latency", ["method", "endpoint"], registry=registry
    )

    @app.before_request
    def _metrics_start() -> None:
        g.metrics_started = time.perf_counter()

    @app.after_request
    def _metrics_record(response):
        endpoint = request.endpoint or "unknown"
        if endpoint != "metrics":
            requests_total.labels(request.method, endpoint, response.status_code).inc()
            started = getattr(g, "metrics_started", None)
            if started is not None:
                latency.labels(request.method, endpoint).observe(time.perf_counter() - started)
        return response

    @public
    def metrics():
        if multiproc_dir:
            from prometheus_client import multiprocess

            combined = CollectorRegistry()
            multiprocess.MultiProcessCollector(combined)
            return Response(generate_latest(combined), mimetype=CONTENT_TYPE_LATEST)
        return Response(generate_latest(registry), mimetype=CONTENT_TYPE_LATEST)

    app.add_url_rule("/metrics", "metrics", metrics)
