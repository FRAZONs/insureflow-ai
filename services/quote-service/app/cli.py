"""Flask CLI commands for operations."""

from __future__ import annotations

import click
from flask import Flask

from .services import quotes_service


def register_cli(app: Flask) -> None:
    @app.cli.command("expire-quotes")
    def expire_quotes() -> None:
        """Mark OPEN/ACCEPTED quotes past valid_until as EXPIRED (idempotent, FR-QUO-05)."""
        count = quotes_service.expire_due()
        click.echo(f"expired {count} quote(s)")
