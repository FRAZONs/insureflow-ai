"""Password policy (FR-ID-02). Pure functions: no Flask or DB imports."""

from __future__ import annotations

import re

MIN_LENGTH = 10
MAX_LENGTH = 128

# A small bundled deny-list of very common passwords (lower-cased).
COMMON_PASSWORDS = frozenset(
    {
        "password1",
        "password12",
        "password123",
        "password1234",
        "passw0rd123",
        "1234567890",
        "12345678910",
        "qwerty1234",
        "qwertyuiop1",
        "iloveyou12",
        "welcome123",
        "welcome1234",
        "admin12345",
        "letmein123",
        "abc1234567",
        "football12",
        "baseball12",
        "monkey1234",
        "dragon1234",
        "sunshine12",
        "princess12",
        "trustno1234",
        "superman12",
        "insurance1",
        "insurance123",
        "changeme123",
        "change-me1",
        "p@ssw0rd123",
        "qwerty12345",
        "india12345",
    }
)


def password_issues(password: str, email: str | None = None) -> list[str]:
    """Return a list of human-readable policy violations (empty means valid)."""
    issues: list[str] = []
    if len(password) < MIN_LENGTH:
        issues.append(f"must be at least {MIN_LENGTH} characters")
    if len(password) > MAX_LENGTH:
        issues.append(f"must be at most {MAX_LENGTH} characters")
    if not re.search(r"[A-Za-z]", password):
        issues.append("must contain a letter")
    if not re.search(r"\d", password):
        issues.append("must contain a digit")
    if password.lower() in COMMON_PASSWORDS:
        issues.append("is too common")
    if email:
        local = email.split("@", 1)[0].lower()
        if len(local) >= 4 and local in password.lower():
            issues.append("must not contain your email name")
    return issues
