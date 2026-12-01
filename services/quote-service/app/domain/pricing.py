"""Deterministic premium calculation, rule set v1 (FR-QUO-02, FR-QUO-03).

Pure functions: no Flask, DB or network. All money is integer paise; multiplicative
factors are exact ``Decimal`` values and the final premium is rounded half-up to the
nearest whole rupee (a multiple of 100 paise).

Formula (rule version 1)::

    base    = sum_insured_paise / 1000 INR (100_000 paise) x base_rate_paise[line] x term_years
    premium = base x age_factor (LIFE/HEALTH/TRAVEL, when age is known)
                   x smoker_factor (LIFE/HEALTH)
                   x term_discount
                   x vehicle_age_factor (MOTOR, when vehicle_age_years is given)
                   x trip_days_factor, region_factor (TRAVEL, when given)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

RULE_VERSION = 1
DISCLAIMER = "Demonstration pricing. Not an actuarial quotation."  # FR-QUO-08
CURRENCY = "INR"
PAISE_PER_THOUSAND_INR = 100_000

LINES = ("LIFE", "HEALTH", "MOTOR", "TRAVEL")
REGIONS = ("DOMESTIC", "ASIA", "EUROPE", "WORLDWIDE_EXCL_US", "WORLDWIDE")

# Annual base rate in paise per INR 1,000 of sum insured.
BASE_RATE_PAISE_PER_THOUSAND: dict[str, int] = {
    "LIFE": 150,  # INR 1.50 per 1,000
    "HEALTH": 1_500,  # INR 15.00 per 1,000
    "MOTOR": 2_000,  # INR 20.00 per 1,000 of IDV
    "TRAVEL": 300,  # INR 3.00 per 1,000 per trip (term is 1 year)
}

# (min_age, max_age inclusive, factor)
AGE_BANDS: tuple[tuple[int, int, Decimal], ...] = (
    (0, 25, Decimal("0.90")),
    (26, 35, Decimal("1.00")),
    (36, 45, Decimal("1.25")),
    (46, 55, Decimal("1.60")),
    (56, 65, Decimal("2.10")),
    (66, 150, Decimal("2.80")),
)
AGE_RATED_LINES = ("LIFE", "HEALTH", "TRAVEL")

SMOKER_FACTORS: dict[str, Decimal] = {"LIFE": Decimal("1.50"), "HEALTH": Decimal("1.30")}

# (min_term, max_term inclusive, factor)
TERM_DISCOUNTS: tuple[tuple[int, int, Decimal], ...] = (
    (1, 1, Decimal("1.00")),
    (2, 2, Decimal("0.96")),
    (3, 3, Decimal("0.93")),
    (4, 9, Decimal("0.90")),
    (10, 100, Decimal("0.85")),
)

VEHICLE_AGE_BANDS: tuple[tuple[int, int, Decimal], ...] = (
    (0, 1, Decimal("1.00")),
    (2, 4, Decimal("1.10")),
    (5, 9, Decimal("1.25")),
    (10, 100, Decimal("1.50")),
)

TRIP_DAY_BANDS: tuple[tuple[int, int, Decimal], ...] = (
    (1, 7, Decimal("0.50")),
    (8, 15, Decimal("0.75")),
    (16, 30, Decimal("1.00")),
    (31, 90, Decimal("1.80")),
    (91, 365, Decimal("3.00")),
)

REGION_FACTORS: dict[str, Decimal] = {
    "DOMESTIC": Decimal("0.60"),
    "ASIA": Decimal("1.00"),
    "EUROPE": Decimal("1.40"),
    "WORLDWIDE_EXCL_US": Decimal("1.60"),
    "WORLDWIDE": Decimal("2.00"),
}


class PricingError(ValueError):
    """Inputs the rule set cannot price (unknown line, out-of-range value)."""


@dataclass(frozen=True)
class RiskProfile:
    age: int | None = None
    smoker: bool | None = None
    vehicle_age_years: int | None = None
    trip_days: int | None = None
    destination_region: str | None = None


@dataclass(frozen=True)
class PriceResult:
    premium_paise: int
    breakdown: list[dict[str, str]] = field(default_factory=list)
    rule_version: int = RULE_VERSION


def format_inr(paise: int | Decimal) -> str:
    """Render paise as ``"12345.67 INR"`` (display only)."""
    rupees = (Decimal(paise) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{rupees} {CURRENCY}"


def _band(bands: tuple[tuple[int, int, Decimal], ...], value: int, what: str) -> tuple[int, int, Decimal]:
    for low, high, factor in bands:
        if low <= value <= high:
            return low, high, factor
    raise PricingError(f"{what} {value} is outside the priced range")


def _effect(factor: Decimal) -> str:
    return f"x{factor}"


def age_factor(age: int) -> Decimal:
    return _band(AGE_BANDS, age, "age")[2]


def term_discount(term_years: int) -> Decimal:
    return _band(TERM_DISCOUNTS, term_years, "term")[2]


def price(line: str, sum_insured_paise: int, term_years: int, risk: RiskProfile) -> PriceResult:
    """Compute the premium and its explainable breakdown."""
    if line not in BASE_RATE_PAISE_PER_THOUSAND:
        raise PricingError(f"unknown product line {line!r}")
    if sum_insured_paise <= 0:
        raise PricingError("sum insured must be positive")
    if term_years <= 0:
        raise PricingError("term must be positive")

    rate = BASE_RATE_PAISE_PER_THOUSAND[line]
    base = Decimal(sum_insured_paise) * rate * term_years / PAISE_PER_THOUSAND_INR
    breakdown: list[dict[str, str]] = [
        {
            "factor": "base_rate",
            "label": f"Base rate for {line} per 1,000 INR sum insured per year, x {term_years} year(s)",
            "value": format_inr(rate),
            "effect": f"={format_inr(base)}",
        }
    ]
    total = base

    if line in AGE_RATED_LINES and risk.age is not None:
        low, high, factor = _band(AGE_BANDS, risk.age, "age")
        total *= factor
        breakdown.append(
            {"factor": "age_band", "label": f"Age band {low}-{high}", "value": str(risk.age), "effect": _effect(factor)}
        )

    if line in SMOKER_FACTORS:
        smoker = bool(risk.smoker)
        factor = SMOKER_FACTORS[line] if smoker else Decimal("1.00")
        total *= factor
        breakdown.append(
            {
                "factor": "smoker",
                "label": "Smoker loading" if smoker else "Non-smoker",
                "value": "true" if smoker else "false",
                "effect": _effect(factor),
            }
        )

    factor = term_discount(term_years)
    total *= factor
    breakdown.append(
        {
            "factor": "term_discount",
            "label": "Multi-year term discount" if factor < 1 else "Single-year term",
            "value": f"{term_years} year(s)",
            "effect": _effect(factor),
        }
    )

    if line == "MOTOR" and risk.vehicle_age_years is not None:
        low, high, factor = _band(VEHICLE_AGE_BANDS, risk.vehicle_age_years, "vehicle age")
        total *= factor
        breakdown.append(
            {
                "factor": "vehicle_age",
                "label": f"Vehicle age {low}-{high} years",
                "value": str(risk.vehicle_age_years),
                "effect": _effect(factor),
            }
        )

    if line == "TRAVEL":
        if risk.trip_days is not None:
            low, high, factor = _band(TRIP_DAY_BANDS, risk.trip_days, "trip days")
            total *= factor
            breakdown.append(
                {
                    "factor": "trip_days",
                    "label": f"Trip length {low}-{high} days",
                    "value": str(risk.trip_days),
                    "effect": _effect(factor),
                }
            )
        if risk.destination_region is not None:
            if risk.destination_region not in REGION_FACTORS:
                raise PricingError(f"unknown destination region {risk.destination_region!r}")
            factor = REGION_FACTORS[risk.destination_region]
            total *= factor
            breakdown.append(
                {
                    "factor": "destination_region",
                    "label": "Destination region",
                    "value": risk.destination_region,
                    "effect": _effect(factor),
                }
            )

    rupees = (total / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    premium = int(rupees) * 100
    breakdown.append(
        {
            "factor": "total",
            "label": "Total premium, rounded half-up to the nearest rupee",
            "value": format_inr(total),
            "effect": f"={format_inr(premium)}",
        }
    )
    return PriceResult(premium_paise=premium, breakdown=breakdown)


def _bands_json(bands: tuple[tuple[int, int, Decimal], ...], unit: str) -> list[dict[str, Any]]:
    return [{f"min_{unit}": low, f"max_{unit}": high, "factor": str(f)} for low, high, f in bands]


def rule_set() -> dict[str, Any]:
    """The v1 rule set as JSON-safe data (factors as exact decimal strings)."""
    from .underwriting import AUTO_APPROVE_LIMIT_PAISE, SMOKER_REFER_AGE

    return {
        "rule_version": RULE_VERSION,
        "currency": CURRENCY,
        "base_rate_paise_per_1000_inr_per_year": dict(BASE_RATE_PAISE_PER_THOUSAND),
        "age_bands": _bands_json(AGE_BANDS, "age"),
        "age_rated_lines": list(AGE_RATED_LINES),
        "smoker_factors": {k: str(v) for k, v in SMOKER_FACTORS.items()},
        "term_discounts": _bands_json(TERM_DISCOUNTS, "years"),
        "vehicle_age_bands": _bands_json(VEHICLE_AGE_BANDS, "years"),
        "trip_day_bands": _bands_json(TRIP_DAY_BANDS, "days"),
        "region_factors": {k: str(v) for k, v in REGION_FACTORS.items()},
        "rounding": "ROUND_HALF_UP to the nearest rupee",
        "underwriting": {
            "auto_approve_limit": {"amount": AUTO_APPROVE_LIMIT_PAISE, "currency": CURRENCY},
            "smoker_refer_above_age": SMOKER_REFER_AGE,
        },
    }
