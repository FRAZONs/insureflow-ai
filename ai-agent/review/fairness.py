"""Bias guard for AI reviews (FR-AI-13, FR-AI-14): personal traits are never a reason.

The reviews never receive age, gender, religion, caste, nationality, location or name (the claim bundle has no
customer identity; the KYC review compares identity fields only for a match). If the model writes about such a
trait anyway, that text is a guess or a bias, so it is removed before anyone sees it. Pure functions.
"""

from __future__ import annotations

import re

PROTECTED = re.compile(
    r"\b(?:"
    r"gender|male|female|woman|women|transgender|"
    r"age[ds]?|aged|years? old|elderly|senior citizens?|too (?:old|young)|"
    r"religio(?:n|us)|hindu|muslim|christian|sikh|jain|buddhist|"
    r"caste|dalit|brahmin|scheduled (?:caste|tribe)|tribal|"
    r"nationality|ethnic(?:ity)?|race|racial|foreigner|"
    r"marital status|married|unmarried|divorced|widow(?:ed)?|"
    r"neighbou?rhood|locality|lives in|resident of|pincode|postcode|"
    r"(?:customer|claimant|applicant)'?s name"
    r")\b",
    re.IGNORECASE,
)
# The KYC review compares the name, date of birth and address by design, so those words are allowed there;
# every other trait is still removed.
KYC_PROTECTED = re.compile(
    r"\b(?:"
    r"gender|male|female|woman|women|transgender|"
    r"religio(?:n|us)|hindu|muslim|christian|sikh|jain|buddhist|"
    r"caste|dalit|brahmin|scheduled (?:caste|tribe)|tribal|"
    r"ethnic(?:ity)?|race|racial|skin|complexion|"
    r"marital status|married|unmarried|divorced|widow(?:ed)?|"
    r"elderly|too (?:old|young)"
    r")\b",
    re.IGNORECASE,
)
_SENTENCES = re.compile(r"(?<=[.!?])\s+")


def protected_terms(text: str, pattern: re.Pattern[str] = PROTECTED) -> list[str]:
    return sorted({m.group(0).lower() for m in pattern.finditer(text or "")})


def strip_protected_sentences(text: str, pattern: re.Pattern[str] = PROTECTED) -> tuple[str, bool]:
    """Remove each sentence that mentions a personal trait. Returns the text and whether anything was removed."""
    sentences = _SENTENCES.split(text or "")
    kept = [s for s in sentences if not pattern.search(s)]
    return " ".join(kept).strip(), len(kept) != len(sentences)


def history_only(evidence: list[str]) -> bool:
    """A finding that rests only on the customer's earlier claims (how often someone claims is never a reason)."""
    return bool(evidence) and set(evidence) <= {"HISTORY"}
