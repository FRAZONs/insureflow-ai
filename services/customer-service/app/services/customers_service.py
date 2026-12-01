"""Customer profile use cases (FR-CUS-01/02/03/06/07/08/09) plus admin stats/audit."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from insureflow_common.auth import Principal
from insureflow_common.errors import BusinessRuleViolation, Conflict, NotFound, ValidationFailed
from insureflow_common.models import record_audit
from insureflow_common.pagination import paginate

from ..clients import identity
from ..domain import rules
from ..extensions import db
from ..models import Address, AuditLog, Customer

PROFILE_FIELDS = (
    "full_name",
    "email",
    "phone",
    "date_of_birth",
    "gender",
    "smoker",
    "annual_income_band",
    "occupation",
)
ADDRESS_FIELDS = ("line1", "line2", "city", "state", "pincode")


def _not_found() -> NotFound:
    return NotFound("Customer not found.", code="CUSTOMER_NOT_FOUND")


def principal_uuid(principal: Principal) -> uuid.UUID:
    try:
        return uuid.UUID(principal.sub)
    except ValueError as exc:  # identity always issues UUID subjects
        raise _not_found() from exc


def _check_date_of_birth(dob: date) -> None:
    issue = rules.date_of_birth_issue(dob, datetime.now(UTC).date())
    if issue:
        raise ValidationFailed(details=[{"field": "date_of_birth", "issue": issue}])


def get_customer(customer_id: uuid.UUID) -> Customer:
    customer = db.session.get(Customer, customer_id)
    if customer is None:
        raise _not_found()
    return customer


def get_accessible(principal: Principal, customer_id: uuid.UUID) -> Customer:
    """Ownership check (skill.md §10.4). Inaccessible customers look like missing ones (404)."""
    customer = db.session.get(Customer, customer_id)
    if customer is None or not rules.can_access_customer(
        principal.role,
        principal.sub,
        str(customer.id),
        str(customer.assigned_agent_id) if customer.assigned_agent_id else None,
    ):
        raise _not_found()
    return customer


def create_customer(principal: Principal, data: dict[str, Any]) -> Customer:
    customer_id = principal_uuid(principal)
    if db.session.get(Customer, customer_id) is not None:
        raise Conflict("A customer profile already exists for this user.", code="CUSTOMER_EXISTS")
    _check_date_of_birth(data["date_of_birth"])
    customer = Customer(id=customer_id, kyc_status=rules.KYC_NOT_STARTED, **{f: data.get(f) for f in PROFILE_FIELDS})
    customer.full_name = customer.full_name.strip()
    customer.addresses.append(Address(type="RESIDENTIAL", is_primary=True, **data["address"]))
    db.session.add(customer)
    record_audit(db.session, AuditLog, "CUSTOMER_CREATED", "customer", customer_id)
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        raise Conflict("A customer profile already exists for this user.", code="CUSTOMER_EXISTS") from exc
    return customer


def update_customer(principal: Principal, customer_id: uuid.UUID, data: dict[str, Any]) -> Customer:
    """PUT (all fields) and PATCH (partial, FR-CUS-10) share this; only supplied keys change."""
    customer = get_accessible(principal, customer_id)
    if "date_of_birth" in data:
        _check_date_of_birth(data["date_of_birth"])
    changed = [f for f in PROFILE_FIELDS if f in data and getattr(customer, f) != data[f]]
    for field in changed:
        setattr(customer, field, data[field].strip() if field == "full_name" else data[field])
    if "address" in data:
        address = customer.address
        if address is None:
            address = Address(type="RESIDENTIAL", is_primary=True)
            customer.addresses.append(address)
        for field in ADDRESS_FIELDS:
            if field in data["address"]:
                setattr(address, field, data["address"][field])
        changed.append("address")
    if changed:
        customer.updated_at = datetime.now(UTC)
    # Only field names are audited, never the PII values.
    record_audit(db.session, AuditLog, "CUSTOMER_UPDATED", "customer", customer.id, details={"fields": changed})
    db.session.commit()
    return customer


def list_customers(principal: Principal, query: dict[str, Any]) -> dict:
    stmt = select(Customer).order_by(Customer.created_at.desc())
    if principal.role == rules.ROLE_AGENT:
        stmt = stmt.where(Customer.assigned_agent_id == principal_uuid(principal))
    if query.get("kyc_status"):
        stmt = stmt.where(Customer.kyc_status == query["kyc_status"])
    if query.get("q"):
        pattern = f"%{query['q'].lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Customer.full_name).like(pattern),
                func.lower(Customer.email).like(pattern),
                Customer.phone.like(pattern),
            )
        )
    if query.get("created_from"):
        stmt = stmt.where(Customer.created_at >= datetime.combine(query["created_from"], time.min, tzinfo=UTC))
    if query.get("created_to"):
        end = datetime.combine(query["created_to"], time.min, tzinfo=UTC) + timedelta(days=1)
        stmt = stmt.where(Customer.created_at < end)
    return paginate(db.session, stmt, query["page"], query["per_page"])


def decide_kyc(customer_id: uuid.UUID, status: str, reason: str | None) -> Customer:
    """FR-CUS-06/07: ADMIN verifies or rejects a PENDING KYC. Audit-logged."""
    customer = get_customer(customer_id)
    if status == rules.KYC_REJECTED and not (reason and reason.strip()):
        raise ValidationFailed(
            "A reason is required when rejecting KYC.", details=[{"field": "reason", "issue": "required"}]
        )
    if customer.kyc_status != rules.KYC_PENDING or not rules.can_transition(customer.kyc_status, status):
        raise Conflict(
            f"KYC cannot move from {customer.kyc_status} to {status}.",
            code="INVALID_KYC_TRANSITION",
        )
    previous = customer.kyc_status
    customer.kyc_status = status
    customer.kyc_rejection_reason = reason.strip() if status == rules.KYC_REJECTED and reason else None
    customer.kyc_reviewed_at = datetime.now(UTC)
    record_audit(
        db.session,
        AuditLog,
        f"KYC_{status}",
        "customer",
        customer.id,
        details={"from": previous, "to": status, "reason": customer.kyc_rejection_reason},
    )
    db.session.commit()
    return customer


def assign_agent(customer_id: uuid.UUID, agent_id: uuid.UUID | None) -> Customer:
    """FR-CUS-09: ADMIN assigns (or, with null, unassigns) an AGENT. The agent is checked with identity."""
    customer = get_customer(customer_id)
    if agent_id is not None:
        user = identity.get_user(agent_id)
        if user is None or user.get("role") != rules.ROLE_AGENT or not user.get("is_active"):
            raise BusinessRuleViolation("The user is not an active agent.", code="INVALID_AGENT")
    previous = customer.assigned_agent_id
    customer.assigned_agent_id = agent_id
    record_audit(
        db.session,
        AuditLog,
        "AGENT_ASSIGNED" if agent_id else "AGENT_UNASSIGNED",
        "customer",
        customer.id,
        details={"from": str(previous) if previous else None, "to": str(agent_id) if agent_id else None},
    )
    db.session.commit()
    return customer


def summary(customer_id: uuid.UUID) -> Customer:
    return get_customer(customer_id)


def stats() -> dict[str, Any]:
    now = datetime.now(UTC)
    by_status = dict(db.session.execute(select(Customer.kyc_status, func.count()).group_by(Customer.kyc_status)).all())
    recent = db.session.execute(
        select(func.count(Customer.id)).where(Customer.created_at >= now - timedelta(days=30))
    ).scalar_one()
    unassigned = db.session.execute(
        select(func.count(Customer.id)).where(Customer.assigned_agent_id.is_(None))
    ).scalar_one()
    return {
        "customers_total": sum(by_status.values()),
        "by_kyc_status": {status: by_status.get(status, 0) for status in rules.KYC_STATUSES},
        "new_last_30_days": recent,
        "unassigned": unassigned,
    }


def audit_page(page: int, per_page: int, action: str | None = None, resource_id: str | None = None) -> dict:
    stmt = select(AuditLog).order_by(AuditLog.occurred_at.desc())
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if resource_id:
        stmt = stmt.where(AuditLog.resource_id == resource_id)
    result = paginate(db.session, stmt, page, per_page)
    result["items"] = [row.to_dict() for row in result["items"]]
    return result
