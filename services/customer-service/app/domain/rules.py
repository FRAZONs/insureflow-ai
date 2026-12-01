"""Customer profile, ownership and KYC rules (FR-CUS-01..09). Pure functions only."""

from __future__ import annotations

import re
from datetime import date

ROLE_CLIENT, ROLE_AGENT, ROLE_ADMIN = "CLIENT", "AGENT", "ADMIN"

GENDERS = ("MALE", "FEMALE", "OTHER")
INCOME_BANDS = ("BELOW_5L", "5L_10L", "10L_25L", "ABOVE_25L")

KYC_NOT_STARTED, KYC_PENDING, KYC_VERIFIED, KYC_REJECTED = "NOT_STARTED", "PENDING", "VERIFIED", "REJECTED"
KYC_STATUSES = (KYC_NOT_STARTED, KYC_PENDING, KYC_VERIFIED, KYC_REJECTED)
KYC_DECISIONS = (KYC_VERIFIED, KYC_REJECTED)

# FR-CUS-04 document types. DRIVING_LICENCE (British spelling) is accepted as an alias.
DOC_TYPES = ("AADHAAR", "PAN", "PASSPORT", "DRIVING_LICENSE", "ADDRESS_PROOF")
DOC_TYPE_ALIASES = {"DRIVING_LICENCE": "DRIVING_LICENSE"}
ACCEPTED_DOC_TYPES = DOC_TYPES + tuple(DOC_TYPE_ALIASES)

MIN_AGE, MAX_AGE = 18, 100

# FR-CUS-06: explicit KYC transition table.
KYC_TRANSITIONS: dict[str, frozenset[str]] = {
    KYC_NOT_STARTED: frozenset({KYC_PENDING}),
    KYC_PENDING: frozenset({KYC_PENDING, KYC_VERIFIED, KYC_REJECTED}),
    KYC_REJECTED: frozenset({KYC_PENDING}),
    KYC_VERIFIED: frozenset(),
}


def calculate_age(date_of_birth: date, today: date) -> int:
    """Completed years between ``date_of_birth`` and ``today``."""
    years = today.year - date_of_birth.year
    if (today.month, today.day) < (date_of_birth.month, date_of_birth.day):
        years -= 1
    return years


def date_of_birth_issue(date_of_birth: date, today: date) -> str | None:
    """Return a human-readable problem with the date of birth, or None when it is acceptable."""
    if date_of_birth >= today:
        return "must be in the past"
    age = calculate_age(date_of_birth, today)
    if age < MIN_AGE:
        return f"customer must be at least {MIN_AGE} years old"
    if age > MAX_AGE:
        return f"customer must be at most {MAX_AGE} years old"
    return None


def can_access_customer(role: str, sub: str, customer_id: str, assigned_agent_id: str | None) -> bool:
    """Ownership rule (skill.md §10.4): own CLIENT, assigned AGENT, any ADMIN."""
    if role == ROLE_ADMIN:
        return True
    if role == ROLE_CLIENT:
        return sub == customer_id
    if role == ROLE_AGENT:
        return assigned_agent_id is not None and sub == assigned_agent_id
    return False


def can_transition(current: str, target: str) -> bool:
    return target in KYC_TRANSITIONS.get(current, frozenset())


def normalize_doc_type(doc_type: str) -> str:
    return DOC_TYPE_ALIASES.get(doc_type, doc_type)


_ID_PATTERNS = {
    "AADHAAR": re.compile(r"^[0-9]{12}$"),
    "PAN": re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$"),
}
_GENERIC_ID = re.compile(r"^[A-Z0-9]{5,20}$")


def id_number_issue(doc_type: str, raw: str) -> str | None:
    """Validate an identity number for the document type (after removing spaces and dashes)."""
    value = re.sub(r"[\s-]", "", raw).upper()
    pattern = _ID_PATTERNS.get(doc_type, _GENERIC_ID)
    return None if pattern.match(value) else "invalid format for document type"


def mask_id_number(doc_type: str, raw: str) -> str:
    """FR-CUS-05: only the last 4 characters survive; the full number is never stored."""
    value = re.sub(r"[\s-]", "", raw).upper()
    last4 = value[-4:]
    if doc_type == "AADHAAR":
        return f"XXXX-XXXX-{last4}"
    return "X" * max(len(value) - 4, 0) + last4
