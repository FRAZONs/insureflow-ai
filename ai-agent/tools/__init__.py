"""The closed tool catalogue (FR-AI-03). There is no SQL, HTTP, code, payment, cancel or claim-decision tool."""

from __future__ import annotations

from . import (
    compare_policies,
    generate_quote,
    get_claim_status,
    get_customer_policies,
    get_customer_profile,
    get_payment_history,
    search_insurance_products,
    search_knowledge_base,
    start_policy_application,
    submit_claim,
)

ALL_TOOLS = (
    search_insurance_products.SPEC,
    search_knowledge_base.SPEC,
    generate_quote.SPEC,
    compare_policies.SPEC,
    get_customer_profile.SPEC,
    get_customer_policies.SPEC,
    get_claim_status.SPEC,
    get_payment_history.SPEC,
    submit_claim.SPEC,
    start_policy_application.SPEC,
)
