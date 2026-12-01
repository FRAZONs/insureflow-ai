"""Tax, invoice and refund arithmetic in integer paise (FR-BIL-04/06/07). No floats."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_TAX_RATE_BPS = 1800  # GST 18% (demo value, configurable by ADMIN)
MAX_TAX_RATE_BPS = 10_000
BPS_DENOMINATOR = 10_000

# Payment types and statuses
TYPE_PREMIUM = "PREMIUM"
TYPE_PAYOUT = "PAYOUT"
PAYMENT_TYPES = (TYPE_PREMIUM, TYPE_PAYOUT)

PENDING = "PENDING"
SUCCEEDED = "SUCCEEDED"
FAILED = "FAILED"
REFUNDED = "REFUNDED"
PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"
PAYMENT_STATUSES = (PENDING, SUCCEEDED, FAILED, REFUNDED, PARTIALLY_REFUNDED)
REFUNDABLE_STATUSES = (SUCCEEDED, PARTIALLY_REFUNDED)
COLLECTED_STATUSES = (SUCCEEDED, PARTIALLY_REFUNDED, REFUNDED)


def compute_tax(amount_paise: int, rate_bps: int) -> int:
    """GST on ``amount_paise`` at ``rate_bps`` basis points, rounded half-up to the paisa."""
    if amount_paise < 0:
        raise ValueError("amount must be non-negative")
    if not 0 <= rate_bps <= MAX_TAX_RATE_BPS:
        raise ValueError("rate_bps must be between 0 and 10000")
    numerator = amount_paise * rate_bps
    return (numerator + BPS_DENOMINATOR // 2) // BPS_DENOMINATOR


@dataclass(frozen=True)
class Charge:
    premium: int
    tax: int
    tax_rate_bps: int

    @property
    def total(self) -> int:
        return self.premium + self.tax


def charge_for_premium(premium_paise: int, rate_bps: int) -> Charge:
    if premium_paise <= 0:
        raise ValueError("premium must be positive")
    return Charge(premium=premium_paise, tax=compute_tax(premium_paise, rate_bps), tax_rate_bps=rate_bps)


def invoice_lines(charge: Charge) -> list[tuple[str, int]]:
    """Invoice line items: premium, GST and total (FR-BIL-06)."""
    pct = f"{charge.tax_rate_bps // 100}.{charge.tax_rate_bps % 100:02d}"
    return [
        ("PREMIUM", charge.premium),
        (f"GST @ {pct}%", charge.tax),
        ("TOTAL", charge.total),
    ]


def invoice_number(year: int, seq: int) -> str:
    """``INV-<YEAR>-<6-digit sequence>``."""
    if seq <= 0 or seq > 999_999:
        raise ValueError("invoice sequence out of range")
    return f"INV-{year}-{seq:06d}"


def status_after_refund(amount: int, already_refunded: int, refund_amount: int) -> str:
    """New payment status after a refund; raises ValueError when the refund is not allowed."""
    if refund_amount <= 0:
        raise ValueError("refund amount must be positive")
    remaining = amount - already_refunded
    if refund_amount > remaining:
        raise ValueError("refund exceeds the refundable balance")
    return REFUNDED if refund_amount == remaining else PARTIALLY_REFUNDED
