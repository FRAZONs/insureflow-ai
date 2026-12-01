import pytest

from app.domain import billing, gateway


def test_tok_success_is_approved_visa_4242():
    """FR-BIL-02: tok_success approves with brand VISA, last4 4242."""
    result = gateway.charge("tok_success", 118_000)
    assert result.approved and result.brand == "VISA" and result.last4 == "4242"
    assert result.gateway_ref.startswith("sim_")


@pytest.mark.parametrize(
    ("token", "code"),
    [
        ("tok_declined", "card_declined"),
        ("tok_insufficient_funds", "insufficient_funds"),
        ("tok_other", "invalid_token"),
    ],
)
def test_declining_tokens(token, code):
    """FR-BIL-02: declined tokens are DECLINED with a decline code."""
    result = gateway.charge(token, 100)
    assert result.outcome == gateway.DECLINED and not result.approved and result.decline_code == code


def test_tok_timeout_is_timeout():
    """FR-BIL-02: tok_timeout leaves the payment pending."""
    assert gateway.charge("tok_timeout", 100).outcome == gateway.TIMEOUT


@pytest.mark.parametrize("amount", [0, -1, 1.5])
def test_charge_rejects_non_positive_or_float(amount):
    """Money is integer paise, never floats."""
    with pytest.raises(ValueError):
        gateway.charge("tok_success", amount)


def test_charge_and_payout_reject_foreign_currency():
    with pytest.raises(ValueError):
        gateway.charge("tok_success", 100, "USD")
    with pytest.raises(ValueError):
        gateway.payout(100, "USD")
    with pytest.raises(ValueError):
        gateway.payout(0)


def test_payout_returns_reference():
    """FR-BIL-09: simulated payouts always succeed."""
    assert gateway.payout(5000).startswith("sim_payout_")


@pytest.mark.parametrize(
    ("amount", "bps", "expected"),
    [
        (100_000, 1800, 18_000),  # exact
        (1, 1800, 0),  # 0.18 paise rounds down
        (3, 1800, 1),  # 0.54 paise rounds up
        (25, 200, 1),  # exactly 0.5 paise rounds half-up
        (24, 200, 0),  # 0.48 paise rounds down
        (123_457, 1800, 22_222),  # 22222.26
        (0, 1800, 0),
        (100, 0, 0),
        (100, 10_000, 100),
    ],
)
def test_compute_tax_integer_half_up(amount, bps, expected):
    """FR-BIL-06: GST in integer paise with explicit half-up rounding."""
    assert billing.compute_tax(amount, bps) == expected


def test_compute_tax_rejects_bad_inputs():
    with pytest.raises(ValueError):
        billing.compute_tax(-1, 1800)
    with pytest.raises(ValueError):
        billing.compute_tax(100, 10_001)
    with pytest.raises(ValueError):
        billing.charge_for_premium(0, 1800)


def test_charge_and_invoice_lines():
    """FR-BIL-06: invoice has premium, GST and total lines."""
    charge = billing.charge_for_premium(1_250_000, billing.DEFAULT_TAX_RATE_BPS)
    assert charge.tax == 225_000 and charge.total == 1_475_000
    assert billing.invoice_lines(charge) == [
        ("PREMIUM", 1_250_000),
        ("GST @ 18.00%", 225_000),
        ("TOTAL", 1_475_000),
    ]
    assert billing.invoice_lines(billing.charge_for_premium(100, 1250))[1][0] == "GST @ 12.50%"


def test_invoice_number_format():
    """FR-BIL-06: unique human-readable number INV-<YEAR>-<6 digits>."""
    assert billing.invoice_number(2026, 42) == "INV-2026-000042"
    with pytest.raises(ValueError):
        billing.invoice_number(2026, 0)
    with pytest.raises(ValueError):
        billing.invoice_number(2026, 1_000_000)


def test_status_after_refund():
    """FR-BIL-04/07: partial vs full refund; never above the refundable balance."""
    assert billing.status_after_refund(1000, 0, 400) == billing.PARTIALLY_REFUNDED
    assert billing.status_after_refund(1000, 400, 600) == billing.REFUNDED
    with pytest.raises(ValueError):
        billing.status_after_refund(1000, 400, 601)
    with pytest.raises(ValueError):
        billing.status_after_refund(1000, 0, 0)
