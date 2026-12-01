"""Common Flask application wiring used by every service's create_app()."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from flask import Flask

from .auth import init_auth, install_access_guard
from .errors import register_error_handlers
from .log import configure_logging, init_request_logging
from .observability import ReadinessCheck, health_blueprint, init_metrics


def create_base_app(
    import_name: str,
    config: Mapping[str, Any],
    *,
    db=None,
    migrate=None,
    api=None,
    migrations_dir: str | None = None,
    readiness_checks: dict[str, ReadinessCheck] | None = None,
) -> Flask:
    """Create a Flask app with logging, metrics, DB, OpenAPI, auth, health and error handling.

    The service registers its own blueprints on ``api`` afterwards.
    """
    app = Flask(import_name)
    app.config.from_mapping(config)
    configure_logging(app.config["SERVICE_NAME"], app.config.get("LOG_LEVEL", "INFO"))
    init_request_logging(app)
    init_metrics(app)
    if db is not None:
        db.init_app(app)
        if migrate is not None:
            migrate.init_app(app, db, directory=migrations_dir or "migrations")
    if api is not None:
        api.init_app(app)
    register_error_handlers(app)  # after api.init_app so our handlers win
    init_auth(app)
    install_access_guard(app)
    app.register_blueprint(health_blueprint(db, readiness_checks))
    return app
