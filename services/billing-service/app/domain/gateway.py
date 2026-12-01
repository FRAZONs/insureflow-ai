"""SIMULATED payment gateway (FR-BIL-02, docs/CONTRACTS.md §7).

This is NOT a real payment processor. No money moves. The outcome is decided by test
tokens produced by the frontend card simulator, so every path can be exercised:

- ``tok_success``            -> APPROVED (brand VISA, last4 4242)
- ``tok_declined``           -> DECLINED (card_declined)
- ``tok_insufficient_funds`` -> DECLINED (insufficient_funds)
- ``tok_timeout``            -> TIMEOUT  (payment stays PENDING)
- anything else              -> DECLINED (invalid_token)

Card numbers and CVVs never reach this module (FR-BIL-03).
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

APPROVED = "APPROVED"
DECLINED = "DECLINED"
TIMEOUT = "TIMEOUT"

TOKEN_SUCCESS = "tok_success"
TOKEN_DECLINED = "tok_declined"
TOKEN_INSUFFICIENT_FUNDS = "tok_insufficient_funds"
TOKEN_TIMEOUT = "tok_timeout"


@dataclass(frozen=True)
class ChargeResult:
    outcome: str
    gateway_ref: str | None = None
    brand: str | None = None
    last4: str | None = None
    decline_code: str | None = None
    message: str | None = None

    @property
    def approved(self) -> bool:
        return self.outcome == APPROVED


def charge(token: str, amount_paise: int, currency: str = "INR") -> ChargeResult:
    """Simulate charging ``amount_paise`` to the payment method behind ``token``."""
    if not isinstance(amount_paise, int) or amount_paise <= 0:
        raise ValueError("amount must be a positive integer number of paise")
    if currency != "INR":
        raise ValueError("only INR is supported")
    if token == TOKEN_SUCCESS:
        return ChargeResult(APPROVED, gateway_ref=f"sim_{secrets.token_hex(8)}", brand="VISA", last4="4242")
    if token == TOKEN_TIMEOUT:
        return ChargeResult(TIMEOUT, message="The payment gateway did not respond in time.")
    if token == TOKEN_INSUFFICIENT_FUNDS:
        return ChargeResult(DECLINED, decline_code="insufficient_funds", message="The card has insufficient funds.")
    if token == TOKEN_DECLINED:
        return ChargeResult(DECLINED, decline_code="card_declined", message="The card was declined.")
    return ChargeResult(DECLINED, decline_code="invalid_token", message="The payment method is not valid.")


def payout(amount_paise: int, currency: str = "INR") -> str:
    """Simulate an outbound payout (FR-BIL-09). Always succeeds; returns a gateway reference."""
    if not isinstance(amount_paise, int) or amount_paise <= 0:
        raise ValueError("amount must be a positive integer number of paise")
    if currency != "INR":
        raise ValueError("only INR is supported")
    return f"sim_payout_{secrets.token_hex(8)}"
