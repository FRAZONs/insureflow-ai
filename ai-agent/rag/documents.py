"""Parsing and validation of approved knowledge documents (pure: no Flask, no DB).

A document is a UTF-8 ``.md`` or ``.txt`` file that starts with a front-matter block:

    ---
    doc_key: health-silver-brochure
    title: Health Silver product brochure
    doc_type: BROCHURE            # BROCHURE | POLICY_WORDING | FAQ | UNDERWRITING_GUIDE
    category: HEALTH              # LIFE | HEALTH | MOTOR | TRAVEL | GENERAL
    product_code: HEALTH_SILVER   # optional
    initial_waiting_days: 30      # optional, POLICY_WORDING with a product_code only: illness waiting period
    version: 2026.1
    effective_from: 2026-01-01
    effective_to: 2026-12-31      # optional
    access_scope: PUBLIC          # PUBLIC (all roles) | STAFF (AGENT, ADMIN)
    approved_by: compliance-team
    ---
    # Body in Markdown ...

Unknown keys, missing keys and invalid values are errors (never silently ignored).
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

DOC_TYPES = ("BROCHURE", "POLICY_WORDING", "FAQ", "UNDERWRITING_GUIDE")
CATEGORIES = ("LIFE", "HEALTH", "MOTOR", "TRAVEL", "GENERAL")
# Which roles may retrieve each scope. Anything else (e.g. RESTRICTED, CONFIDENTIAL) is refused at ingestion.
SCOPE_ROLES: dict[str, frozenset[str]] = {
    "PUBLIC": frozenset({"CLIENT", "AGENT", "ADMIN"}),
    "STAFF": frozenset({"AGENT", "ADMIN"}),
}
SUPPORTED_SUFFIXES = (".md", ".txt")
MAX_FILE_BYTES = 2 * 1024 * 1024
MIN_BODY_CHARS = 20

REQUIRED = ("doc_key", "title", "doc_type", "category", "version", "effective_from", "access_scope", "approved_by")
OPTIONAL = ("product_code", "effective_to", "initial_waiting_days")
MAX_WAITING_DAYS = 3650

_DOC_KEY = re.compile(r"^[a-z0-9][a-z0-9._-]{1,79}$")
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
_PRODUCT = re.compile(r"^[A-Z0-9_]{2,64}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FM_LINE = re.compile(r"^([a-z_]+)\s*:\s*(.*?)\s*$")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Text that tries to address the model. Not blocked (approved documents may legitimately quote such text),
# but reported so the approver can review it. Retrieval always treats document text as untrusted data.
_SUSPICIOUS = re.compile(
    r"ignore (all |any )?(previous|prior|above) instructions|system prompt|you are now|<\s*/?\s*tool_result"
    r"|disregard (the |all )?(rules|instructions)",
    re.IGNORECASE,
)


class DocumentError(ValueError):
    def __init__(self, source: str, problems: list[str]):
        super().__init__(f"{source}: " + "; ".join(problems))
        self.source = source
        self.problems = problems


@dataclass
class ParsedDocument:
    source: str
    meta: dict[str, Any]
    body: str
    sha256: str
    warnings: list[str] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, str]:
        return self.meta["doc_key"], self.meta["version"]


def roles_for_scope(scope: str) -> frozenset[str]:
    return SCOPE_ROLES.get(scope, frozenset())


def scopes_for_role(role: str) -> list[str]:
    return sorted(scope for scope, roles in SCOPE_ROLES.items() if role in roles)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return _CTRL.sub("", text)


def _split_front_matter(text: str) -> tuple[list[str], str] | None:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, min(len(lines), 60)):
        if lines[i].strip() == "---":
            return lines[1:i], "\n".join(lines[i + 1 :])
    return None


def _parse_date(value: str, name: str, problems: list[str]) -> date | None:
    if not _DATE.match(value):
        problems.append(f"{name} must be YYYY-MM-DD")
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        problems.append(f"{name} is not a valid date")
        return None


def validate_meta(raw: dict[str, str]) -> tuple[dict[str, Any], list[str]]:
    problems: list[str] = []
    unknown = sorted(set(raw) - set(REQUIRED) - set(OPTIONAL))
    if unknown:
        problems.append("unknown front-matter keys: " + ", ".join(unknown))
    for key in REQUIRED:
        if not raw.get(key):
            problems.append(f"missing required key '{key}'")
    meta: dict[str, Any] = {}
    if raw.get("doc_key"):
        if _DOC_KEY.match(raw["doc_key"]):
            meta["doc_key"] = raw["doc_key"]
        else:
            problems.append("doc_key must be lowercase letters, digits, '.', '_' or '-' (2-80 chars)")
    if raw.get("version"):
        if _VERSION.match(raw["version"]):
            meta["version"] = raw["version"]
        else:
            problems.append("version must be 1-32 chars of letters, digits, '.', '_' or '-'")
    if raw.get("title"):
        if len(raw["title"]) <= 200:
            meta["title"] = raw["title"]
        else:
            problems.append("title must be at most 200 characters")
    for key, allowed in (("doc_type", DOC_TYPES), ("category", CATEGORIES)):
        if raw.get(key):
            if raw[key] in allowed:
                meta[key] = raw[key]
            else:
                problems.append(f"{key} must be one of {', '.join(allowed)}")
    if raw.get("access_scope"):
        if raw["access_scope"] in SCOPE_ROLES:
            meta["access_scope"] = raw["access_scope"]
        else:
            problems.append(
                f"access_scope '{raw['access_scope'][:32]}' cannot be indexed; allowed: {', '.join(SCOPE_ROLES)}. "
                "Restricted or private documents must not be added to the knowledge base."
            )
    if raw.get("approved_by"):
        if len(raw["approved_by"]) <= 120:
            meta["approved_by"] = raw["approved_by"]
        else:
            problems.append("approved_by must be at most 120 characters")
    meta["product_code"] = None
    if raw.get("product_code"):
        if _PRODUCT.match(raw["product_code"]):
            meta["product_code"] = raw["product_code"]
        else:
            problems.append("product_code must be UPPER_SNAKE_CASE")
    if raw.get("effective_from"):
        meta["effective_from"] = _parse_date(raw["effective_from"], "effective_from", problems)
    meta["effective_to"] = (
        _parse_date(raw["effective_to"], "effective_to", problems) if raw.get("effective_to") else None
    )
    if meta.get("effective_from") and meta.get("effective_to") and meta["effective_to"] < meta["effective_from"]:
        problems.append("effective_to is before effective_from")
    if raw.get("initial_waiting_days"):
        # Read by the claim review's waiting-period rule (FR-AI-13). Only set when present, so documents without it
        # keep their content hash (versions are immutable).
        value = raw["initial_waiting_days"]
        if not value.isdigit() or int(value) > MAX_WAITING_DAYS:
            problems.append(f"initial_waiting_days must be a whole number of days from 0 to {MAX_WAITING_DAYS}")
        elif raw.get("doc_type") != "POLICY_WORDING" or not raw.get("product_code"):
            problems.append("initial_waiting_days is only allowed on a POLICY_WORDING with a product_code")
        else:
            meta["initial_waiting_days"] = int(value)
    return meta, problems


def content_hash(meta: dict[str, Any], body: str) -> str:
    canonical = json.dumps({k: str(v) if v is not None else None for k, v in sorted(meta.items())}, sort_keys=True)
    return hashlib.sha256((canonical + "\n" + body).encode("utf-8")).hexdigest()


def parse_text(text: str, source: str) -> ParsedDocument:
    """Parse and validate one document's text. Raises DocumentError listing every problem found."""
    text = normalize_text(text)
    split = _split_front_matter(text)
    if split is None:
        raise DocumentError(source, ["missing front-matter block (a '---' line, key: value lines, then '---')"])
    fm_lines, body = split
    raw: dict[str, str] = {}
    problems: list[str] = []
    for line in fm_lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _FM_LINE.match(line)
        if not m:
            problems.append(f"invalid front-matter line: {line[:60]!r}")
            continue
        key, value = m.group(1), m.group(2).strip().strip('"').strip("'")
        if key in raw:
            problems.append(f"duplicate front-matter key '{key}'")
        raw[key] = value
    meta, meta_problems = validate_meta(raw)
    problems += meta_problems
    body = body.strip()
    if len(body) < MIN_BODY_CHARS:
        problems.append(f"document body is empty or shorter than {MIN_BODY_CHARS} characters")
    if problems:
        raise DocumentError(source, problems)
    warnings = []
    hit = _SUSPICIOUS.search(body)
    if hit:
        warnings.append(f"contains instruction-like text ({hit.group(0)[:40]!r}); review before approving")
    return ParsedDocument(source=source, meta=meta, body=body, sha256=content_hash(meta, body), warnings=warnings)


def parse_file(path: Path, source: str) -> ParsedDocument:
    if path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise DocumentError(source, [f"unsupported file type '{path.suffix}'; use {' or '.join(SUPPORTED_SUFFIXES)}"])
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise DocumentError(source, [f"cannot read file ({type(exc).__name__})"]) from exc
    if size > MAX_FILE_BYTES:
        raise DocumentError(source, [f"file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB"])
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentError(source, ["file is not valid UTF-8"]) from exc
    except OSError as exc:
        raise DocumentError(source, [f"cannot read file ({type(exc).__name__})"]) from exc
    return parse_text(text, source)


@dataclass
class Discovery:
    files: list[tuple[Path, str]]  # (path, source label relative to the given root)
    skipped: list[tuple[str, str]]  # (source, reason): reported, never silent
    errors: list[DocumentError]


def discover(paths: list[Path]) -> Discovery:
    """Expand files and directories into candidate documents. README.md and dotfiles are skipped (and reported)."""
    found = Discovery([], [], [])
    for root in paths:
        if root.is_file():
            found.files.append((root, root.name))
            continue
        if not root.is_dir():
            found.errors.append(DocumentError(str(root.name or root), ["path does not exist"]))
            continue
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            rel = path.relative_to(root).as_posix()
            if any(part.startswith(".") for part in path.relative_to(root).parts):
                found.skipped.append((rel, "hidden file"))
            elif path.name.lower() == "readme.md":
                found.skipped.append((rel, "README (documentation, not knowledge)"))
            else:
                found.files.append((path, rel))
    return found
