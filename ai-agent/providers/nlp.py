"""Slot extraction for the demo router: lines, amounts (lakh/crore/₹), terms, age, dates, claim types."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from difflib import get_close_matches

LINE_WORDS = {
    "HEALTH": r"health|medical|mediclaim|hospital",
    "LIFE": r"\blife\b|term plan|term insurance",
    "MOTOR": r"motor|\bcar\b|\bbike\b|vehicle|two[- ]wheeler|scooter",
    "TRAVEL": r"travel|\btrip\b|abroad|holiday",
}
# Single words that name a line, for typo-tolerant matching ("medicl", "helth", "insurence" are close to these).
LINE_KEYWORDS = {
    **dict.fromkeys(
        ("health", "medical", "mediclaim", "hospital", "hospitalisation", "hospitalization", "doctor", "surgery"),
        "HEALTH",
    ),
    **dict.fromkeys(("life", "term", "death", "nominee"), "LIFE"),
    **dict.fromkeys(("motor", "car", "bike", "vehicle", "scooter", "motorcycle", "two-wheeler"), "MOTOR"),
    **dict.fromkeys(("travel", "trip", "abroad", "holiday", "overseas", "vacation"), "TRAVEL"),
}
FUZZY_CUTOFF = 0.8
_WORDS = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?")


def closest(word: str, vocabulary: list[str] | tuple[str, ...] | set[str]) -> str | None:
    """The vocabulary word a (possibly misspelt) word means: exact, or one close spelling for words of 4+ letters."""
    word = word.lower()
    if word in vocabulary:
        return word
    if len(word) < 4:
        return None
    match = get_close_matches(word, list(vocabulary), n=1, cutoff=FUZZY_CUTOFF)
    return match[0] if match else None


def fuzzy_line(text: str) -> str | None:
    """The one line that the words of ``text`` name, allowing typos; None when none or several lines match."""
    lines = {LINE_KEYWORDS[w] for w in (closest(t, LINE_KEYWORDS) for t in _WORDS.findall(text.lower())) if w}
    return lines.pop() if len(lines) == 1 else None


CLAIM_TYPE_WORDS = {
    "HOSPITALIZATION": r"hospital|admitted|surgery|fever|dengue|illness",
    "ACCIDENT": r"accident|crash|injur",
    "THEFT": r"theft|stolen|burglar",
    "VEHICLE_DAMAGE": r"vehicle damage|car damage|dent",
    "OUTPATIENT": r"outpatient|opd|consultation",
    "TRIP_CANCELLATION": r"trip cancel",
    "BAGGAGE_LOSS": r"baggage|luggage",
}
_UNIT = {
    "lakh": 10**5,
    "lakhs": 10**5,
    "lac": 10**5,
    "lacs": 10**5,
    "l": 10**5,
    "crore": 10**7,
    "crores": 10**7,
    "cr": 10**7,
    "k": 10**3,
    "thousand": 10**3,
}
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")


def _strip_dates(text: str) -> str:
    return _DMY.sub(" ", _ISO.sub(" ", _UUID.sub(" ", text)))


def parse_amount(text: str) -> float | None:
    """Amount in rupees: '10 lakh', '1.5 crore', '₹2,50,000', 'Rs 5000', '500k'."""
    t = _strip_dates(text.lower())
    m = re.search(r"(\d+(?:\.\d+)?)\s*(crores?|cr|lakhs?|lacs?|thousand|k)\b", t) or re.search(
        r"(\d+(?:\.\d+)?)(l)\b", t
    )
    if m:
        return float(m.group(1)) * _UNIT[m.group(2)]
    m = re.search(r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*(?:\.\d+)?)", t) or re.search(
        r"(\d[\d,]*(?:\.\d+)?)\s*(?:rupees|inr)\b", t
    )
    if m:
        return float(m.group(1).replace(",", ""))
    for m in re.finditer(r"\b(\d[\d,]{3,}(?:\.\d+)?)\b", t):
        tail = t[m.end() : m.end() + 8]
        if re.match(r"\s*(years?|yrs?|days?)", tail):
            continue
        return float(m.group(1).replace(",", ""))
    return None


def parse_term(text: str) -> int | None:
    t = text.lower()
    m = re.search(
        r"(?:for|term of|over|tenure of?|period of)\s*(\d{1,2})\s*(?:years?|yrs?)\b(?!\s*old)", t
    ) or re.search(r"\b(\d{1,2})[- ]?(?:years?|yrs?)[- ](?:term|plan|policy|cover|coverage)\b", t)
    return int(m.group(1)) if m else None


def parse_age(text: str) -> int | None:
    t = text.lower()
    m = (
        re.search(r"\b(\d{1,3})\s*(?:years?|yrs?)\s*old\b", t)
        or re.search(r"\b(?:age|aged)\s*(?:is\s*)?(\d{1,3})\b", t)
        or re.search(r"\bi\s*(?:am|'m|\u2019m)\s*(\d{1,3})\b(?!\s*(?:lakh|crore|k\b))", t)
        or re.search(r"\b(\d{1,3})\s*y/?o\b", t)
    )
    if m and 0 < int(m.group(1)) <= 100:
        return int(m.group(1))
    return None


def parse_smoker(text: str) -> bool | None:
    t = text.lower()
    if re.search(r"non[- ]?smoker|don'?t smoke|do not smoke|never smoke|no smoking|not a smoker|i don'?t smoke", t):
        return False
    if re.search(r"\bsmoker\b|\bi smoke\b|\bsmoke\b", t):
        return True
    return None


def parse_dob(text: str) -> str | None:
    for m in _ISO.finditer(text):
        before = text[max(0, m.start() - 25) : m.start()].lower()
        if re.search(r"born|dob|birth", before):
            return m.group(0)
    return None


def parse_line(text: str) -> str | None:
    t = text.lower()
    for line, pattern in LINE_WORDS.items():
        if re.search(pattern, t):
            return line
    return fuzzy_line(t)


def parse_date(text: str, today: date | None = None) -> str | None:
    today = today or date.today()
    t = text.lower()
    if "yesterday" in t:
        return (today - timedelta(days=1)).isoformat()
    if re.search(r"\btoday\b", t):
        return today.isoformat()
    for m in _ISO.finditer(text):
        before = text[max(0, m.start() - 25) : m.start()].lower()
        if not re.search(r"born|dob|birth", before):
            return m.group(0)
    m = _DMY.search(text)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None
    return None


def parse_claim_type(text: str) -> str | None:
    t = text.lower()
    for ctype, pattern in CLAIM_TYPE_WORDS.items():
        if re.search(pattern, t):
            return ctype
    return None


def parse_uuid(text: str) -> str | None:
    m = _UUID.search(text)
    return m.group(0).lower() if m else None


def age_to_dob(age: int, today: date | None = None) -> str:
    today = today or date.today()
    try:
        return today.replace(year=today.year - age).isoformat()
    except ValueError:  # 29 Feb
        return today.replace(year=today.year - age, day=28).isoformat()


@dataclass
class Slots:
    line: str | None = None
    amount: float | None = None
    term: int | None = None
    age: int | None = None
    dob: str | None = None
    smoker: bool | None = None
    vehicle_age: int | None = None
    trip_days: int | None = None
    region: str | None = None
    plan_hint: str | None = None

    @property
    def has_risk(self) -> bool:
        return self.age is not None or self.dob is not None or self.smoker is not None

    def merge(self, text: str) -> None:
        for name, value in (
            ("line", parse_line(text)),
            ("amount", parse_amount(text)),
            ("term", parse_term(text)),
            ("age", parse_age(text)),
            ("dob", parse_dob(text)),
            ("smoker", parse_smoker(text)),
        ):
            if value is not None:
                setattr(self, name, value)
        t = text.lower()
        m = re.search(r"(\d{1,2})[- ]years?[- ]old\s+(?:car|bike|vehicle|scooter)", t)
        if m:
            self.vehicle_age = int(m.group(1))
        m = re.search(r"(\d{1,3})\s*days?\b", t)
        if m:
            self.trip_days = int(m.group(1))
        for region in ("worldwide_excl_us", "worldwide", "domestic", "asia", "europe"):
            if region.replace("_", " ") in t or region in t:
                self.region = region.upper()
                break
        m = re.search(r"\b(platinum|gold|silver|bronze|basic|plus|comprehensive|two wheeler)\b", t)
        if m:
            self.plan_hint = m.group(1)

    def risk_inputs(self, line: str | None) -> dict:
        out: dict = {}
        if self.dob:
            out["date_of_birth"] = self.dob
        elif self.age is not None:
            out["date_of_birth"] = age_to_dob(self.age)
        if self.smoker is not None:
            out["smoker"] = self.smoker
        if line == "MOTOR" and self.vehicle_age is not None:
            out["vehicle_age_years"] = self.vehicle_age
        if line == "TRAVEL":
            if self.trip_days:
                out["trip_days"] = self.trip_days
            if self.region:
                out["destination_region"] = self.region
        return out
