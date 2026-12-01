"""Flask CLI commands for operations."""

from __future__ import annotations

import click
from flask import Flask, current_app

from insureflow_common.models import record_audit

from .extensions import db
from .models import AuditLog
from .services import auth_service


def register_cli(app: Flask) -> None:
    @app.cli.command("create-admin")
    @click.option("--email", default=None, help="Defaults to BOOTSTRAP_ADMIN_EMAIL")
    @click.option("--password", default=None, help="Defaults to BOOTSTRAP_ADMIN_PASSWORD")
    @click.option("--full-name", default="Platform Administrator")
    def create_admin(email: str | None, password: str | None, full_name: str) -> None:
        """Create the first ADMIN account (idempotent)."""
        email = email or current_app.config.get("BOOTSTRAP_ADMIN_EMAIL")
        password = password or current_app.config.get("BOOTSTRAP_ADMIN_PASSWORD")
        if not email or not password:
            raise click.UsageError("email and password are required (flags or BOOTSTRAP_ADMIN_* env vars)")
        if auth_service.get_user_by_email(email) is not None:
            click.echo(f"admin {email} already exists")
            return
        user = auth_service.create_user(email, password, full_name, None, "ADMIN")
        record_audit(db.session, AuditLog, "ADMIN_BOOTSTRAPPED", "user", user.id, actor_id="cli", actor_role="SYSTEM")
        db.session.commit()
        click.echo(f"created admin {email}")
