from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain import pricing
from app.domain.pricing import PricingError, RiskProfile, format_inr, price, rule_set

GOLDEN = json.loads((Path(__file__).parent / "golden" / "pricing_v1.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=[c["name"] for c in GOLDEN["cases"]])
def test_golden_premiums(case):
    """FR-QUO-02/03: rule set v1 is locked; the same inputs always give the same premium."""
    result = price(case["line"], case["sum_insured"], case["term_years"], RiskProfile(**case["risk"]))
    assert result.premium_paise == case["premium"]
    assert result.rule_version == GOLDEN["rule_version"] == pricing.RULE_VERSION
    if "effects" in case:
        assert [item["effect"] for item in result.breakdown] == case["effects"]


def test_premium_is_integer_paise_rounded_to_rupee():
    """FR-QUO-02: money is integer paise, never float."""
    result = price("HEALTH", 12345600, 2, RiskProfile(age=40))
    assert isinstance(result.premium_paise, int)
    assert result.premium_paise % 100 == 0


def test_breakdown_shape_matches_contract():
    """FR-QUO-03: each breakdown item has factor, label, value, effect strings."""
    result = price("LIFE", 100_000_000, 10, RiskProfile(age=45, smoker=False))
    assert result.breakdown[0]["factor"] == "base_rate"
    assert result.breakdown[-1]["factor"] == "total"
    for item in result.breakdown:
        assert set(item) == {"factor", "label", "value", "effect"}
        assert all(isinstance(v, str) for v in item.values())


def test_pricing_is_deterministic():
    """FR-QUO-03: reproducible calculation."""
    args = ("TRAVEL", 30_000_000, 1, RiskProfile(age=33, trip_days=20, destination_region="ASIA"))
    assert price(*args) == price(*args)


@pytest.mark.parametrize(
    ("age", "factor"),
    [(18, "0.90"), (25, "0.90"), (26, "1.00"), (35, "1.00"), (36, "1.25"), (46, "1.60"), (56, "2.10"), (66, "2.80")],
)
def test_age_band_boundaries(age, factor):
    """FR-QUO-02: age band factor."""
    assert pricing.age_factor(age) == Decimal(factor)


@pytest.mark.parametrize(("term", "factor"), [(1, "1.00"), (2, "0.96"), (3, "0.93"), (5, "0.90"), (10, "0.85")])
def test_term_discount(term, factor):
    """FR-QUO-02: term factor."""
    assert pricing.term_discount(term) == Decimal(factor)


def test_smoker_loading_only_for_life_and_health():
    """FR-QUO-02: smoker factor applies to LIFE/HEALTH only."""
    health_s = price("HEALTH", 50_000_000, 1, RiskProfile(age=30, smoker=True)).premium_paise
    health_n = price("HEALTH", 50_000_000, 1, RiskProfile(age=30, smoker=False)).premium_paise
    assert health_s == health_n * 13 // 10
    motor = price("MOTOR", 50_000_000, 1, RiskProfile(age=30, smoker=True))
    assert all(item["factor"] != "smoker" for item in motor.breakdown)


def test_motor_ignores_age_and_travel_extras_optional():
    """FR-QUO-02: line extras only when the risk input is given."""
    motor = price("MOTOR", 50_000_000, 1, RiskProfile(age=70))
    assert [i["factor"] for i in motor.breakdown] == ["base_rate", "term_discount", "total"]
    travel = price("TRAVEL", 50_000_000, 1, RiskProfile(age=30))
    assert "trip_days" not in [i["factor"] for i in travel.breakdown]


@pytest.mark.parametrize(
    ("line", "si", "term", "risk"),
    [
        ("PET", 100, 1, RiskProfile()),
        ("HEALTH", 0, 1, RiskProfile()),
        ("HEALTH", 100, 0, RiskProfile()),
        ("HEALTH", 100, 1, RiskProfile(age=-1)),
        ("MOTOR", 100, 1, RiskProfile(vehicle_age_years=-1)),
        ("TRAVEL", 100, 1, RiskProfile(trip_days=0)),
        ("TRAVEL", 100, 1, RiskProfile(destination_region="MARS")),
        ("HEALTH", 100, 101, RiskProfile()),
    ],
)
def test_invalid_inputs_raise(line, si, term, risk):
    with pytest.raises(PricingError):
        price(line, si, term, risk)


def test_format_inr():
    assert format_inr(123456) == "1234.56 INR"
    assert format_inr(Decimal("0.5")) == "0.01 INR"


def test_rule_set_is_json_safe_and_versioned():
    """FR-QUO-02: rule set exposed with its version; no floats."""
    rules = rule_set()
    assert rules["rule_version"] == 1
    text = json.dumps(rules)
    assert json.loads(text)["underwriting"]["auto_approve_limit"] == {"amount": 500_000_000, "currency": "INR"}

    def no_floats(value):
        if isinstance(value, dict):
            return all(no_floats(v) for v in value.values())
        if isinstance(value, list):
            return all(no_floats(v) for v in value)
        return not isinstance(value, float)

    assert no_floats(rules)
