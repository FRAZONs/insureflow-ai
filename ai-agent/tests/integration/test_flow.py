"""End-to-end demo flows through the harness with a mocked gateway (no network)."""

from __future__ import annotations

import json

import responses

from tests.helpers import GW, POLICY_ID, QUOTE_ID, error_body, page, policy, quote


def _bodies(gw, method, path):
    return [
        json.loads(c.request.body)
        for c in gw.calls
        if c.request.method == method and c.request.url.split("?")[0] == GW + path
    ]


def test_demo_quote_apply_confirm_flow(client, send, new_conv, hdr, gw, products_mock):
    """FR-AI-01/03/04/10: search -> quote -> apply proposal (not executed) -> confirm -> pay link."""
    gw.add(responses.POST, f"{GW}/api/quotes", json=quote(), status=201)
    conv = new_conv(hdr)
    resp, events = send(conv, hdr, "I want health insurance for myself with coverage of 10 lakhs")
    assert resp.mimetype == "text/event-stream"
    assert resp.headers["Cache-Control"] == "no-cache" and resp.headers["X-Accel-Buffering"] == "no"
    names = [e for e, _ in events]
    assert names == ["tool_status", "tool_status", "tool_status", "tool_status", "message", "done"]
    first, second, third, _fourth = (d for _, d in events[:4])
    assert (first["tool"], first["state"], first["label"]) == (
        "search_insurance_products",
        "running",
        "Searching products…",
    )
    assert (second["id"], second["state"]) == (first["id"], "done")
    assert (third["tool"], third["state"]) == ("generate_quote", "running")
    message = events[4][1]
    assert [c["type"] for c in message["cards"]] == ["products", "quote"]
    assert "₹10,00,000" in message["content"] and "₹12,345.67" in message["content"]
    assert "apply" in message["content"].lower()
    assert message["disclaimer"] and "not an actuarial" in message["disclaimer"]
    # the quote was requested in paise, with the end user's own bearer token (FR-AI-02)
    quote_body = _bodies(gw, "POST", "/api/quotes")[0]
    assert quote_body["sum_insured"] == {"amount": 100_000_000, "currency": "INR"}
    assert quote_body["product_code"] == "HEALTH_SILVER"
    assert gw.calls[-1].request.headers["Authorization"] == hdr["Authorization"]

    gw.add(
        responses.POST, f"{GW}/api/quotes/{QUOTE_ID}/accept", json={"id": QUOTE_ID, "status": "ACCEPTED"}, status=200
    )
    gw.add(responses.POST, f"{GW}/api/policies", json=policy(), status=201)
    _, events = send(conv, hdr, "Yes, apply")
    names = [e for e, _ in events]
    assert "confirmation_required" in names and names[-1] == "done"
    conf = dict(events)["confirmation_required"]
    assert conf["tool"] == "start_policy_application" and conf["args"] == {"quote_id": QUOTE_ID}
    assert QUOTE_ID in conf["summary"] and conf["expires_at"].endswith("Z")
    assert not _bodies(gw, "POST", "/api/policies"), "must NOT execute before the user confirms"
    assert not _bodies(gw, "POST", f"/api/quotes/{QUOTE_ID}/accept"), "the quote is only accepted after confirming"
    detail = client.get(f"/api/agent/conversations/{conv}", headers=hdr).get_json()
    assert [p["action_id"] for p in detail["pending_actions"]] == [conf["action_id"]]

    out = client.post(f"/api/agent/actions/{conf['action_id']}/confirm", headers=hdr)
    assert out.status_code == 200
    body = out.get_json()
    assert body["status"] == "EXECUTED"
    assert body["link"] == {"label": "Pay now", "to": f"/policies/{POLICY_ID}/pay"}
    assert body["cards"][0]["type"] == "action_result" and body["cards"][0]["link"] == body["link"]
    assert body["message"]["disclaimer"] is None
    assert _bodies(gw, "POST", "/api/policies") == [{"quote_id": QUOTE_ID}]
    assert len(_bodies(gw, "POST", f"/api/quotes/{QUOTE_ID}/accept")) == 1
    detail = client.get(f"/api/agent/conversations/{conv}", headers=hdr).get_json()
    assert detail["pending_actions"] == []
    assert (
        detail["messages"][-1]["role"] == "assistant" and detail["messages"][-1]["cards"][0]["type"] == "action_result"
    )
    assert detail["title"].startswith("I want health insurance")


def test_missing_risk_input_asks_user_then_quotes(client, send, new_conv, hdr, gw, products_mock):
    """FR-AI-01: a RISK_INPUT_REQUIRED error becomes a question, then the follow-up completes the quote."""
    gw.add(responses.POST, f"{GW}/api/quotes", json=error_body("RISK_INPUT_REQUIRED", "age unknown"), status=400)
    conv = new_conv(hdr)
    _, events = send(conv, hdr, "health insurance with 10 lakh cover")
    message = dict(events)["message"]
    assert "age" in message["content"].lower() and "smoke" in message["content"].lower()
    assert [e for e, d in events if e == "tool_status" and d["state"] == "error"]
    gw.replace(responses.POST, f"{GW}/api/quotes", json=quote(), status=201)
    _, events = send(conv, hdr, "I'm 34 and I don't smoke")
    message = dict(events)["message"]
    assert [c["type"] for c in message["cards"]] == ["products", "quote"]
    body = _bodies(gw, "POST", "/api/quotes")[-1]
    assert body["risk_inputs"]["smoker"] is False and body["risk_inputs"]["date_of_birth"]


def test_explain_premium_uses_last_quote(client, send, new_conv, hdr, gw, products_mock):
    """FR-AI-01: explain my premium works from the earlier quote card (grounded)."""
    gw.add(responses.POST, f"{GW}/api/quotes", json=quote(), status=201)
    conv = new_conv(hdr)
    send(conv, hdr, "health insurance 10 lakh")
    _, events = send(conv, hdr, "explain my premium")
    msg = dict(events)["message"]
    assert "Base premium" in msg["content"] and "₹12,345.67" in msg["content"]
    assert "could not be verified" not in msg["content"]


def test_policies_payments_profile_claim_status(client, send, new_conv, hdr, gw):
    """FR-AI-01/03: read tools produce cards."""
    gw.add(responses.GET, f"{GW}/api/policies", json=page([policy()]), status=200)
    gw.add(
        responses.GET,
        f"{GW}/api/payments/customer/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        json=page(
            [{"id": POLICY_ID, "amount": {"amount": 500000, "currency": "INR"}, "status": "SUCCEEDED", "paid_at": None}]
        ),
    )
    gw.add(
        responses.GET,
        f"{GW}/api/customers/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        json={
            "full_name": "Asha Rao",
            "kyc_status": "VERIFIED",
            "email": "a@example.com",
            "date_of_birth": "1990-01-01",
            "address": {"line1": "secret"},
        },
    )
    claim = {
        "id": QUOTE_ID,
        "claim_number": "CLM-2026-000123",
        "status": "UNDER_REVIEW",
        "claimed_amount": {"amount": 5000000, "currency": "INR"},
        "approved_amount": None,
        "history": [{"to_status": "SUBMITTED", "comment": None, "at": "2026-11-01T00:00:00Z"}],
    }
    gw.add(responses.GET, f"{GW}/api/claims/customer/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", json=page([claim]))
    gw.add(responses.GET, f"{GW}/api/claims/{QUOTE_ID}", json=claim)
    conv = new_conv(hdr)
    msg = dict(send(conv, hdr, "show my policies")[1])["message"]
    assert msg["cards"][0]["type"] == "policies" and f"/policies/{POLICY_ID}/pay" in msg["content"]
    msg = dict(send(conv, hdr, "my payment history")[1])["message"]
    assert msg["cards"][0]["type"] == "payments" and "₹5,000" in msg["content"]
    msg = dict(send(conv, hdr, "what is my KYC status")[1])["message"]
    assert msg["cards"][0] == {
        "type": "profile",
        "profile": {"full_name": "Asha Rao", "kyc_status": "VERIFIED", "email": "a@example.com"},
    }
    msg = dict(send(conv, hdr, "status of claim CLM-2026-000123")[1])["message"]
    assert msg["cards"][0]["type"] == "claim" and "UNDER_REVIEW" in msg["content"] and "₹50,000" in msg["content"]


def test_compare_plans(client, send, new_conv, hdr, gw, products_mock):
    """FR-AI-01: comparison card + disclaimer."""
    opts = [
        {
            "product_code": "HEALTH_SILVER",
            "product_name": "Health Silver",
            "premium": {"amount": 1000000, "currency": "INR"},
            "decision": "APPROVED",
            "sum_insured": {"amount": 50000000, "currency": "INR"},
        },
        {
            "product_code": "HEALTH_GOLD",
            "product_name": "Health Gold",
            "premium": {"amount": 1500000, "currency": "INR"},
            "decision": "APPROVED",
            "sum_insured": {"amount": 50000000, "currency": "INR"},
        },
    ]
    gw.add(responses.POST, f"{GW}/api/quotes/compare", json={"options": opts}, status=200)
    conv = new_conv(hdr)
    _, events = send(conv, hdr, "compare health plans")
    msg = dict(events)["message"]
    assert msg["cards"][-1]["type"] == "comparison" and msg["disclaimer"]
    assert "₹10,000" in msg["content"] and "₹15,000" in msg["content"]


def test_file_claim_conversation_then_confirm(client, send, new_conv, hdr, gw):
    """FR-AI-01/04: the demo collects claim slots conversationally, then proposes submit_claim."""
    pol = {**policy("ACTIVE"), "policy_number": "POL-2026-000001"}
    gw.add(responses.GET, f"{GW}/api/policies", json=page([pol]))
    conv = new_conv(hdr)
    _, events = send(conv, hdr, "I want to file a claim")
    msg = dict(events)["message"]
    assert "amount" in msg["content"] and "describe what happened" in msg["content"]
    assert "confirmation_required" not in [e for e, _ in events]
    _, events = send(conv, hdr, "₹50,000 on 2026-11-20 because I was hospitalised with dengue fever")
    conf = dict(events)["confirmation_required"]
    assert conf["tool"] == "submit_claim"
    assert conf["args"]["claimed_amount"] == {"amount": 5000000, "currency": "INR"}
    assert conf["args"]["claim_type"] == "HOSPITALIZATION" and conf["args"]["policy_id"] == POLICY_ID
    assert "₹50,000" in conf["summary"]
    assert not _bodies(gw, "POST", "/api/claims")
    created = {
        "id": QUOTE_ID,
        "claim_number": "CLM-2026-000009",
        "status": "SUBMITTED",
        "claimed_amount": {"amount": 5000000, "currency": "INR"},
    }
    gw.add(responses.POST, f"{GW}/api/claims", json=created, status=201)
    out = client.post(f"/api/agent/actions/{conf['action_id']}/confirm", headers=hdr).get_json()
    assert out["status"] == "EXECUTED" and "CLM-2026-000009" in out["summary"]
    assert _bodies(gw, "POST", "/api/claims")[0] == conf["args"]


def test_confirm_backend_failure_is_failed_not_500(client, send, new_conv, hdr, gw, products_mock):
    """FR-AI-04: execution errors (422 KYC_NOT_VERIFIED) -> 200 FAILED with the backend's message."""
    gw.add(responses.POST, f"{GW}/api/quotes", json=quote(), status=201)
    conv = new_conv(hdr)
    send(conv, hdr, "health insurance 10 lakh")
    _, events = send(conv, hdr, "yes apply")
    conf = dict(events)["confirmation_required"]
    gw.add(
        responses.POST, f"{GW}/api/quotes/{QUOTE_ID}/accept", json={"id": QUOTE_ID, "status": "ACCEPTED"}, status=200
    )
    gw.add(
        responses.POST,
        f"{GW}/api/policies",
        json=error_body("KYC_NOT_VERIFIED", "KYC must be verified before applying for a policy."),
        status=422,
    )
    out = client.post(f"/api/agent/actions/{conf['action_id']}/confirm", headers=hdr)
    assert out.status_code == 200
    body = out.get_json()
    assert body["status"] == "FAILED" and "KYC must be verified" in body["summary"] and body["link"] is None


def _to_confirmation(send, new_conv, hdr, gw):
    gw.add(responses.POST, f"{GW}/api/quotes", json=quote(), status=201)
    conv = new_conv(hdr)
    send(conv, hdr, "health insurance 10 lakh")
    _, events = send(conv, hdr, "Yes, apply")
    return dict(events)["confirmation_required"]


def test_confirm_with_already_accepted_quote_still_applies(client, send, new_conv, hdr, gw, products_mock):
    """FR-AI-04: a quote that is already ACCEPTED (409 on accept) does not block the application."""
    conf = _to_confirmation(send, new_conv, hdr, gw)
    gw.add(
        responses.POST,
        f"{GW}/api/quotes/{QUOTE_ID}/accept",
        json=error_body("INVALID_QUOTE_STATUS", "already accepted"),
        status=409,
    )
    gw.add(responses.POST, f"{GW}/api/policies", json=policy(), status=201)
    body = client.post(f"/api/agent/actions/{conf['action_id']}/confirm", headers=hdr).get_json()
    assert body["status"] == "EXECUTED"
    assert len(_bodies(gw, "POST", "/api/policies")) == 1


def test_confirm_stops_when_the_quote_cannot_be_accepted(client, send, new_conv, hdr, gw, products_mock):
    """FR-AI-04: an expired or declined quote fails clearly and no policy is created."""
    conf = _to_confirmation(send, new_conv, hdr, gw)
    gw.add(
        responses.POST,
        f"{GW}/api/quotes/{QUOTE_ID}/accept",
        json=error_body("QUOTE_EXPIRED", "This quote has expired."),
        status=422,
    )
    gw.add(responses.POST, f"{GW}/api/policies", json=policy(), status=201)
    body = client.post(f"/api/agent/actions/{conf['action_id']}/confirm", headers=hdr).get_json()
    assert body["status"] == "FAILED" and "expired" in body["summary"].lower()
    assert not _bodies(gw, "POST", "/api/policies")
