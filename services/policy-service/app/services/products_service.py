"""Product catalogue use cases (FR-POL-01/02)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from insureflow_common.errors import BusinessRuleViolation, Conflict, NotFound
from insureflow_common.models import record_audit
from insureflow_common.pagination import paginate

from ..extensions import db
from ..models import AuditLog, Product

_MONEY_FIELDS = {"min_sum_insured": "min_sum_insured_amount", "max_sum_insured": "max_sum_insured_amount"}


def list_products(page: int, per_page: int, line: str | None = None, active: bool | None = None) -> dict:
    stmt = select(Product).order_by(Product.line, Product.code)
    if line:
        stmt = stmt.where(Product.line == line)
    if active is not None:
        stmt = stmt.where(Product.is_active.is_(active))
    return paginate(db.session, stmt, page, per_page)


def get_product(ref: str) -> Product:
    """Look a product up by UUID id or by its code."""
    product = None
    try:
        product = db.session.get(Product, uuid.UUID(ref))
    except ValueError:
        product = get_product_by_code(ref, raise_missing=False)
    if product is None:
        raise NotFound("Product not found.", code="PRODUCT_NOT_FOUND")
    return product


def get_product_by_code(code: str, *, raise_missing: bool = True) -> Product | None:
    product = db.session.execute(select(Product).where(Product.code == code)).scalar_one_or_none()
    if product is None and raise_missing:
        raise NotFound("Product not found.", code="PRODUCT_NOT_FOUND")
    return product


def _apply(product: Product, data: dict[str, Any]) -> list[str]:
    changed = []
    for key, value in data.items():
        if key in _MONEY_FIELDS:
            setattr(product, _MONEY_FIELDS[key], value["amount"])
            product.currency = value["currency"]
        else:
            setattr(product, key, value)
        changed.append(key)
    if product.min_sum_insured_amount > product.max_sum_insured_amount:
        raise BusinessRuleViolation(
            "max_sum_insured must be greater than or equal to min_sum_insured.", code="INVALID_PRODUCT_BOUNDS"
        )
    if product.min_entry_age > product.max_entry_age:
        raise BusinessRuleViolation(
            "max_entry_age must be greater than or equal to min_entry_age.", code="INVALID_PRODUCT_BOUNDS"
        )
    return sorted(changed)


def create_product(data: dict[str, Any]) -> Product:
    if get_product_by_code(data["code"], raise_missing=False) is not None:
        raise Conflict("A product with this code already exists.", code="PRODUCT_CODE_EXISTS")
    product = Product(code=data["code"])
    _apply(product, {k: v for k, v in data.items() if k != "code"})
    db.session.add(product)
    try:
        db.session.flush()
    except IntegrityError as exc:
        db.session.rollback()
        raise Conflict("A product with this code already exists.", code="PRODUCT_CODE_EXISTS") from exc
    record_audit(db.session, AuditLog, "PRODUCT_CREATED", "product", product.id, details={"code": product.code})
    db.session.commit()
    return product


def update_product(ref: str, data: dict[str, Any]) -> Product:
    product = get_product(ref)
    try:
        changed = _apply(product, data)
    except BusinessRuleViolation:
        db.session.rollback()
        raise
    action = "PRODUCT_DEACTIVATED" if data.get("is_active") is False else "PRODUCT_UPDATED"
    record_audit(db.session, AuditLog, action, "product", product.id, details={"code": product.code, "fields": changed})
    db.session.commit()
    return product
