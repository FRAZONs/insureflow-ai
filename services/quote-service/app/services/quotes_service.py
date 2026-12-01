"""Quotation use cases (FR-QUO-01..06, FR-QUO-08): pricing, underwriting, lifecycle, ownership."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from flask import current_app
from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError

from insureflow_common import ROLE_CLIENT
from insureflow_common.auth import Principal
from insureflow_common.errors import (
    BusinessRuleViolation,
    Conflict,
    DependencyUnavailable,
    NotFound,
    ValidationFailed,
)
from insureflow_common.models import record_audit
from insureflow_common.pagination import paginate

from ..clients import customer_client, policy_client
from ..domain import states
from ..domain.pricing import DISCLAIMER, RULE_VERSION, PriceResult, PricingError, RiskProfile, price
from ..domain.underwriting import DECLINE, Decision, ProductBounds, age_on, decide
from ..extensions import db
from ..models import AuditLog, Quote

log = logging.getLogger(__name__)

PREFILL_FIELDS = ("date_of_birth", "smoker", "gender")


def _now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- pricing helpers


@dataclass(frozen=True)
class ResolvedRisk:
    profile: RiskProfile
    inputs: dict[str, Any]
    profile_unverified: bool


def _parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def resolve_risk(requested: dict[str, Any], principal: Principal) -> ResolvedRisk:
    """Merge request inputs over the customer's profile; degrade when the profile is unavailable."""
    summary = customer_client.get_summary(principal.sub) if principal.role == ROLE_CLIENT else None
    merged: dict[str, Any] = {}
    if summary:
        for key in PREFILL_FIELDS:
            if summary.get(key) is not None:
                merged[key] = summary[key]
    merged.update({k: v for k, v in requested.items() if v is not None})

    dob = _parse_date(merged.get("date_of_birth"))
    if dob is not None:
        merged["date_of_birth"] = dob.isoformat()
        age: int | None = age_on(dob, _now().date())
    else:
        merged.pop("date_of_birth", None)
        profile_age = summary.get("age") if summary else None
        age = profile_age if isinstance(profile_age, int) and not isinstance(profile_age, bool) else None
    if age is None:
        raise ValidationFailed(
            "The applicant's age is unknown.",
            code="RISK_INPUT_REQUIRED",
            details=[{"field": "risk_inputs.date_of_birth", "issue": "required when no customer profile is available"}],
        )
    if age < 0:
        raise ValidationFailed(
            "The date of birth is in the future.",
            details=[{"field": "risk_inputs.date_of_birth", "issue": "must not be in the future"}],
        )
    merged["age"] = age
    profile = RiskProfile(
        age=age,
        smoker=bool(merged.get("smoker", False)),
        vehicle_age_years=merged.get("vehicle_age_years"),
        trip_days=merged.get("trip_days"),
        destination_region=merged.get("destination_region"),
    )
    return ResolvedRisk(profile=profile, inputs=merged, profile_unverified=summary is None)


def _bounds(product: dict[str, Any]) -> ProductBounds:
    try:
        return ProductBounds(
            min_sum_insured_paise=int(product["min_sum_insured"]["amount"]),
            max_sum_insured_paise=int(product["max_sum_insured"]["amount"]),
            term_options_years=tuple(int(t) for t in product["term_options_years"]),
            min_entry_age=int(product["min_entry_age"]),
            max_entry_age=int(product["max_entry_age"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        log.error("invalid product payload from policy-service", extra={"product_code": product.get("code")})
        raise DependencyUnavailable("The policy service returned an invalid product.") from exc


def _price_and_decide(
    product: dict[str, Any], sum_insured: int, term_years: int, risk: ResolvedRisk
) -> tuple[PriceResult, Decision]:
    try:
        priced = price(product.get("line", ""), sum_insured, term_years, risk.profile)
    except PricingError as exc:
        raise BusinessRuleViolation(str(exc), code="PRICING_NOT_AVAILABLE") from exc
    decision = decide(
        _bounds(product),
        age=risk.profile.age or 0,
        sum_insured_paise=sum_insured,
        term_years=term_years,
        smoker=bool(risk.profile.smoker),
    )
    return priced, decision


# --------------------------------------------------------------------------- loading and expiry


def _not_found() -> NotFound:
    return NotFound("Quote not found.", code="QUOTE_NOT_FOUND")


def _expire_if_due(quote: Quote) -> bool:
    if quote.status in states.EXPIRABLE and quote.valid_until <= _now():
        quote.status = states.EXPIRED
        record_audit(db.session, AuditLog, "QUOTE_EXPIRED", "quote", quote.id, actor_id="system", actor_role="SYSTEM")
        return True
    return False


def _commit() -> None:
    try:
        db.session.commit()
    except StaleDataError as exc:
        db.session.rollback()
        raise Conflict("The quote was modified concurrently.", code="CONCURRENT_MODIFICATION") from exc


def _load(quote_id: uuid.UUID) -> Quote:
    quote = db.session.get(Quote, quote_id)
    if quote is None:
        raise _not_found()
    if _expire_if_due(quote):
        _commit()
    return quote


def _ensure_customer_access(principal: Principal, customer_id: uuid.UUID | str) -> None:
    """CLIENTs see only their own data (404 to avoid enumeration); ADMIN sees everything."""
    if principal.role == ROLE_CLIENT and principal.sub != str(customer_id):
        raise _not_found()


def get_quote(quote_id: uuid.UUID, principal: Principal) -> Quote:
    quote = db.session.get(Quote, quote_id)
    if quote is None:
        raise _not_found()
    _ensure_customer_access(principal, quote.customer_id)
    if _expire_if_due(quote):
        _commit()
    return quote


def get_internal(quote_id: uuid.UUID) -> Quote:
    return _load(quote_id)


# --------------------------------------------------------------------------- use cases


def create_quote(data: dict[str, Any], principal: Principal) -> Quote:
    product = policy_client.get_product(data["product_code"])
    risk = resolve_risk(data.get("risk_inputs") or {}, principal)
    sum_insured = data["sum_insured"]["amount"]
    priced, decision = _price_and_decide(product, sum_insured, data["term_years"], risk)
    quote = Quote(
        id=uuid.uuid4(),
        customer_id=uuid.UUID(principal.sub),
        product_code=product["code"],
        product_line=product["line"],
        sum_insured_amount=sum_insured,
        premium_amount=priced.premium_paise,
        currency="INR",
        term_years=data["term_years"],
        breakdown=priced.breakdown,
        decision=decision.decision,
        decision_reasons=decision.reasons,
        status=states.OPEN,
        valid_until=_now() + timedelta(days=current_app.config["QUOTE_VALIDITY_DAYS"]),
        risk_inputs=risk.inputs,
        rule_version=priced.rule_version,
        profile_unverified=risk.profile_unverified,
    )
    db.session.add(quote)
    record_audit(
        db.session,
        AuditLog,
        "QUOTE_CREATED",
        "quote",
        quote.id,
        details={
            "product_code": quote.product_code,
            "decision": quote.decision,
            "premium_amount": quote.premium_amount,
            "profile_unverified": quote.profile_unverified,
        },
    )
    _commit()
    return quote


def list_for_customer(
    customer_id: uuid.UUID, principal: Principal, page: int, per_page: int, status: str | None = None
) -> dict[str, Any]:
    _ensure_customer_access(principal, customer_id)
    due = db.session.execute(
        select(Quote).where(
            Quote.customer_id == customer_id,
            Quote.status.in_(states.EXPIRABLE),
            Quote.valid_until <= _now(),
        )
    ).scalars()
    expired = [q for q in due if _expire_if_due(q)]  # expire every due quote (no short-circuit)
    if expired:
        _commit()
    stmt = select(Quote).where(Quote.customer_id == customer_id).order_by(Quote.created_at.desc())
    if status:
        stmt = stmt.where(Quote.status == status)
    return paginate(db.session, stmt, page, per_page)


def accept_quote(quote_id: uuid.UUID, principal: Principal) -> Quote:
    quote = get_quote(quote_id, principal)
    if quote.status == states.EXPIRED:
        raise BusinessRuleViolation("The quote has expired. Please request a new quote.", code="QUOTE_EXPIRED")
    if not states.can_transition(quote.status, states.ACCEPTED):
        raise Conflict(f"A {quote.status} quote cannot be accepted.", code="INVALID_QUOTE_STATUS")
    if quote.decision == DECLINE:
        raise BusinessRuleViolation("A declined quote cannot be accepted.", code="QUOTE_DECLINED")
    quote.status = states.ACCEPTED
    quote.accepted_at = _now()
    record_audit(db.session, AuditLog, "QUOTE_ACCEPTED", "quote", quote.id, details={"decision": quote.decision})
    _commit()
    return quote


def withdraw_quote(quote_id: uuid.UUID, principal: Principal) -> Quote:
    quote = get_quote(quote_id, principal)
    if not states.can_transition(quote.status, states.WITHDRAWN):
        raise Conflict(f"A {quote.status} quote cannot be withdrawn.", code="INVALID_QUOTE_STATUS")
    quote.status = states.WITHDRAWN
    record_audit(db.session, AuditLog, "QUOTE_WITHDRAWN", "quote", quote.id)
    _commit()
    return quote


def convert_quote(quote_id: uuid.UUID, policy_id: uuid.UUID) -> Quote:
    """Mark an ACCEPTED quote as CONVERTED into ``policy_id`` (idempotent for the same policy)."""
    quote = _load(quote_id)
    if quote.status == states.CONVERTED:
        if quote.policy_id == policy_id:
            return quote
        raise Conflict("The quote was already converted into another policy.", code="QUOTE_ALREADY_CONVERTED")
    if not states.can_transition(quote.status, states.CONVERTED):
        raise Conflict(f"A {quote.status} quote cannot be converted.", code="QUOTE_NOT_ACCEPTED")
    quote.status = states.CONVERTED
    quote.policy_id = policy_id
    quote.converted_at = _now()
    record_audit(db.session, AuditLog, "QUOTE_CONVERTED", "quote", quote.id, details={"policy_id": str(policy_id)})
    _commit()
    return quote


def compare(data: dict[str, Any], principal: Principal) -> dict[str, Any]:
    """Price 2-4 products for one set of inputs without persisting anything (FR-QUO-06)."""
    products = [policy_client.get_product(code) for code in data["product_codes"]]
    risk = resolve_risk(data.get("risk_inputs") or {}, principal)
    sum_insured = data["sum_insured"]["amount"]
    options = []
    for product in products:
        priced, decision = _price_and_decide(product, sum_insured, data["term_years"], risk)
        options.append(
            {
                "product_code": product["code"],
                "product_name": product.get("name", product["code"]),
                "product_line": product["line"],
                "sum_insured": {"amount": sum_insured, "currency": "INR"},
                "term_years": data["term_years"],
                "premium": {"amount": priced.premium_paise, "currency": "INR"},
                "breakdown": priced.breakdown,
                "decision": decision.decision,
                "decision_reasons": decision.reasons,
                "coverage": {
                    "min_sum_insured": product.get("min_sum_insured"),
                    "max_sum_insured": product.get("max_sum_insured"),
                    "term_options_years": product.get("term_options_years", []),
                    "features": product.get("features", []),
                    "exclusions": product.get("exclusions", []),
                },
            }
        )
    return {
        "options": options,
        "risk_inputs": risk.inputs,
        "rule_version": RULE_VERSION,
        "profile_unverified": risk.profile_unverified,
        "disclaimer": DISCLAIMER,
    }


def expire_due() -> int:
    """Mark every OPEN/ACCEPTED quote past ``valid_until`` as EXPIRED (idempotent)."""
    due = db.session.execute(
        select(Quote).where(Quote.status.in_(states.EXPIRABLE), Quote.valid_until <= _now())
    ).scalars()
    count = sum(1 for q in due if _expire_if_due(q))
    _commit()
    return count
