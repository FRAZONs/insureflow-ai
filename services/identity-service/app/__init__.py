"""Identity Service application factory."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from flask import Flask

from insureflow_common.app import create_base_app

from .config import load_config
from .extensions import api, db, migrate

MIGRATIONS_DIR = str(Path(__file__).resolve().parent.parent / "migrations")


def create_app(overrides: Mapping[str, Any] | None = None) -> Flask:
    app = create_base_app(
        __name__,
        load_config(overrides),
        db=db,
        migrate=migrate,
        api=api,
        migrations_dir=MIGRATIONS_DIR,
    )
    from . import models  # noqa: F401  (register models with SQLAlchemy metadata)
    from .cli import register_cli
    from .routes import BLUEPRINTS

    for blueprint in BLUEPRINTS:
        api.register_blueprint(blueprint)
    register_cli(app)
    return app
