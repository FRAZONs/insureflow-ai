"""Pagination helpers (skill.md §5.2)."""

from __future__ import annotations

import math
from typing import Any

from marshmallow import Schema, fields, validate
from sqlalchemy import func, select


class PageQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1, max=10_000))
    per_page = fields.Integer(load_default=20, validate=validate.Range(min=1, max=100))


def page_schema(item_schema: type[Schema], name: str) -> type[Schema]:
    """Build a response schema ``{items, page, per_page, total, pages}`` for an item schema."""
    return Schema.from_dict(
        {
            "items": fields.List(fields.Nested(item_schema)),
            "page": fields.Integer(),
            "per_page": fields.Integer(),
            "total": fields.Integer(),
            "pages": fields.Integer(),
        },
        name=name,
    )


def paginate(session, stmt, page: int, per_page: int) -> dict[str, Any]:
    """Execute a SQLAlchemy select with offset pagination."""
    total = session.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    items = session.execute(stmt.limit(per_page).offset((page - 1) * per_page)).scalars().all()
    return {
        "items": items,
        "page": page,
        "per_page": per_page,
        "total": total,
        "pages": math.ceil(total / per_page) if total else 0,
    }
