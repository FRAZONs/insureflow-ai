"""Pattern checks shared by the services: Indian ID numbers, phone numbers and customer free text (FR-CUS-04/05).

Pure functions, no Flask or DB. Checks are structural only: a number that passes may still not exist; only the
issuing authority can confirm that. Nothing here stores or logs a full ID number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- Verhoeff (Aadhaar check digit)

_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_valid(digits: str) -> bool:
    check = 0
    for i, ch in enumerate(reversed(digits)):
        check = _D[check][_P[i % 8][int(ch)]]
    return check == 0


def verhoeff_check_digit(digits: str) -> str:
    """The digit to append so that ``digits + d`` passes Verhoeff (used to build valid-looking test data)."""
    check = 0
    for i, ch in enumerate(reversed(digits)):
        check = _D[check][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[check])


# --------------------------------------------------------------------------- ID numbers

# PAN: 5 letters, 4 digits, 1 letter; the 4th letter is the holder type (P person, C company, H HUF, F firm, ...).
_PAN = re.compile(r"^[A-Z]{3}[ABCFGHJLPT][A-Z][0-9]{4}[A-Z]$")
# Aadhaar: 12 digits, never starting with 0 or 1, Verhoeff check digit.
_AADHAAR = re.compile(r"^[2-9][0-9]{11}$")
# Indian passport: a letter (not Q, X, Z), then 7 digits, the first and last non-zero.
_PASSPORT = re.compile(r"^[A-PR-WY][1-9][0-9]{5}[1-9]$")
# Driving licence: state code (2 letters), RTO (2 digits), issue year (4 digits), 7-digit serial.
_DRIVING_LICENSE = re.compile(r"^[A-Z]{2}[0-9]{2}(19|20)[0-9]{2}[0-9]{7}$")
_GENERIC_ID = re.compile(r"^[A-Z0-9]{5,20}$")


def normalize_id(raw: str) -> str:
    return re.sub(r"[\s-]", "", raw or "").upper()


def id_number_issue(doc_type: str, raw: str) -> str | None:
    """A human-readable problem with an identity number for its document type, or None when it looks valid."""
    value = normalize_id(raw)
    if doc_type == "AADHAAR":
        if not _AADHAAR.match(value):
            return "an Aadhaar number has 12 digits and does not start with 0 or 1"
        if not verhoeff_valid(value):
            return "this is not a valid Aadhaar number (check digit mismatch)"
        return None
    if doc_type == "PAN":
        return None if _PAN.match(value) else "a PAN looks like ABCPE1234F (5 letters, 4 digits, 1 letter)"
    if doc_type == "PASSPORT":
        return None if _PASSPORT.match(value) else "an Indian passport number is 1 letter and 7 digits, like K1234567"
    if doc_type == "DRIVING_LICENSE":
        if not _DRIVING_LICENSE.match(value):
            return "a driving licence number looks like MH12 20110012345 (state, RTO, year, 7 digits)"
        return None
    return None if _GENERIC_ID.match(value) else "invalid format for document type"


def mask_id_number(doc_type: str, raw: str) -> str:
    """Only the last 4 characters survive (FR-CUS-05; UIDAI masking for Aadhaar)."""
    value = normalize_id(raw)
    last4 = value[-4:]
    if doc_type == "AADHAAR":
        return f"XXXX-XXXX-{last4}"
    return "X" * max(len(value) - 4, 0) + last4


# --------------------------------------------------------------------------- contact details

_INDIAN_MOBILE = re.compile(r"^(?:\+?91)?[6-9][0-9]{9}$")
_INTERNATIONAL = re.compile(r"^\+(?!91)[1-9][0-9]{7,14}$")


def phone_issue(raw: str) -> str | None:
    """Indian mobile (10 digits starting 6-9, optional +91) or an international number with its + country code."""
    value = re.sub(r"[\s()-]", "", raw or "")
    if _INDIAN_MOBILE.match(value) or _INTERNATIONAL.match(value):
        return None
    return "enter a 10-digit Indian mobile number (starting 6-9, optional +91) or an international number with +"


# --------------------------------------------------------------------------- free text

INSTRUCTION_PATTERN = re.compile(
    r"ignore (?:all |any )?(?:previous|prior|above|earlier) (?:instructions|rules)"
    r"|disregard (?:the |all |any )?(?:rules|instructions)"
    r"|system prompt|you are now|act as (?:an? )?(?:admin|reviewer|assistant|ai)"
    r"|<\s*/?\s*(?:tool_result|system|assistant)\b"
    r"|note to (?:the )?(?:ai|reviewer|assistant|model)"
    r"|(?:ai|model|reviewer|assistant)[,:]? (?:must|should|please) (?:approve|accept|recommend)"
    r"|(?:approve|accept) this claim (?:immediately|now|automatically)"
    r"|recommend (?:accept|approval)\b",
    re.IGNORECASE,
)
_PII_PATTERNS: dict[str, re.Pattern[str]] = {
    "AADHAAR": re.compile(r"(?<!\d)[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}(?!\d)"),
    "PAN": re.compile(r"\b[A-Z]{3}[ABCFGHJLPT][A-Z][0-9]{4}[A-Z]\b", re.IGNORECASE),
    "PHONE": re.compile(r"(?<!\d)(?:\+91[ -]?)?[6-9][0-9]{9}(?!\d)"),
    "EMAIL": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "CARD": re.compile(r"(?<!\d)(?:[0-9][ -]?){13,19}(?!\d)"),
}
_PII_LABELS = {"AADHAAR": "[AADHAAR]", "PAN": "[PAN]", "PHONE": "[PHONE]", "EMAIL": "[EMAIL]", "CARD": "[NUMBER]"}


@dataclass
class TextScan:
    """What a scan of customer text found. ``redacted`` is the text with personal data replaced by labels."""

    redacted: str
    instruction_like: list[str] = field(default_factory=list)
    personal_data: list[str] = field(default_factory=list)

    @property
    def flags(self) -> list[str]:
        out = [f"PERSONAL_DATA:{kind}" for kind in self.personal_data]
        if self.instruction_like:
            out.insert(0, "INSTRUCTION_LIKE_TEXT")
        return out


def scan_text(text: str | None) -> TextScan:
    """Find instruction-like text (prompt injection aimed at an AI reviewer) and personal data in customer text."""
    text = text or ""
    found = [m.group(0)[:60] for m in INSTRUCTION_PATTERN.finditer(text)]
    kinds: list[str] = []
    redacted = text
    for kind, pattern in _PII_PATTERNS.items():
        if pattern.search(redacted):
            kinds.append(kind)
            redacted = pattern.sub(_PII_LABELS[kind], redacted)
    return TextScan(redacted=redacted, instruction_like=found, personal_data=kinds)
