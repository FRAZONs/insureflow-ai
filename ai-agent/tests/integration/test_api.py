"""HTTP contract: info, conversations, validation, auth, rate limiting, audit and stats."""

from __future__ import annotations

import json

import responses
from agent import create_app  # noqa: F401  (import check)

from app.extensions import db
from app.models import ToolAudit
from insureflow_common.auth import undeclared_routes
from tests.helpers import GW, call, error_body, page, policy, quote, say
from tests.integration.conftest import CLIENT_SUB


def test_every_route_declares_access(app):
    """NFR/skill §10: deny-by-default route declarations."""
    assert undeclared_routes(app) == []


def test_info_mode_provider_and_tools_by_role(client, hdr, admin_hdr):
    """FR-AI-09/11: demo mode reported; ADMIN gets read tools only."""
    body = client.get("/api/agent/info", headers=hdr).get_json()
    assert body["mode"] == "demo" and body["provider"] == "demo" and body["model"] is None
    assert body["suggested_prompts"] and all(isinstance(p, str) for p in body["suggested_prompts"])
    tiers = {t["name"]: t["tier"] for t in body["tools"]}
    assert tiers["submit_claim"] == "CONFIRM" and tiers["start_policy_application"] == "CONFIRM"
    assert tiers["generate_quote"] == "READ" and tiers["search_knowledge_base"] == "READ" and len(tiers) == 10
    admin = {t["name"]: t["tier"] for t in client.get("/api/agent/info", headers=admin_hdr).get_json()["tools"]}
    assert "CONFIRM" not in admin.values() and "generate_quote" not in admin and "get_customer_policies" in admin


def test_info_requires_auth(client):
    """FR-AI-02: unauthenticated -> 401 envelope."""
    resp = client.get("/api/agent/info")
    assert resp.status_code == 401 and resp.get_json()["error"]["code"] == "UNAUTHORIZED"
    assert client.post("/api/agent/conversations").status_code == 401


def test_conversation_lifecycle_and_ownership(client, new_conv, send, hdr, other_hdr, gw):
    """FR-AI-10: list newest first, own-only, delete -> 204, others -> 404."""
    c1 = new_conv(hdr)
    c2 = new_conv(hdr)
    other = new_conv(other_hdr)
    send(c1, hdr, "hello there, this is a very long first message " + "x" * 80)
    listing = client.get("/api/agent/conversations?page=1&per_page=10", headers=hdr).get_json()
    assert [i["id"] for i in listing["items"]] == [c1, c2]  # c1 updated most recently
    assert listing["total"] == 2
    assert len(listing["items"][0]["title"]) <= 60 and listing["items"][0]["title"].startswith("hello there")
    assert listing["items"][1]["title"] is None
    detail = client.get(f"/api/agent/conversations/{c1}", headers=hdr).get_json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["cards"] == [] and detail["messages"][0]["created_at"].endswith("Z")
    for method, path in (("get", f"/api/agent/conversations/{other}"), ("delete", f"/api/agent/conversations/{other}")):
        assert getattr(client, method)(path, headers=hdr).status_code == 404
    assert (
        client.post(f"/api/agent/conversations/{other}/messages", json={"content": "hi"}, headers=hdr).status_code
        == 404
    )
    assert client.get(f"/api/agent/conversations/{c1}", headers=other_hdr).status_code == 404
    assert client.delete(f"/api/agent/conversations/{c2}", headers=hdr).status_code == 204
    assert client.get(f"/api/agent/conversations/{c2}", headers=hdr).status_code == 404


def test_message_validation(client, new_conv, hdr):
    """FR-AI-12: 400 envelope for bad bodies; pre-stream failures are JSON, not SSE."""
    conv = new_conv(hdr)
    url = f"/api/agent/conversations/{conv}/messages"
    for body in ({"content": ""}, {"content": "   "}, {"content": "x" * 2001}, {}, {"content": "hi", "extra": 1}):
        resp = client.post(url, json=body, headers=hdr)
        assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "VALIDATION_ERROR", body
    assert client.post(url, json={"content": "hi"}).status_code == 401
    assert (
        client.post(
            f"/api/agent/conversations/{'0' * 8}-0000-4000-8000-{'0' * 12}/messages",
            json={"content": "hi"},
            headers=hdr,
        ).status_code
        == 404
    )


def test_rate_limit_per_minute_and_day(client, app, new_conv, send, hdr, monkeypatch):
    """FR-AI-12: 429 with Retry-After once the per-user limit is reached (configurable)."""
    monkeypatch.setitem(app.config, "AGENT_RATE_PER_MIN", 2)
    conv = new_conv(hdr)
    assert send(conv, hdr, "hi")[0].status_code == 200
    assert send(conv, hdr, "hi again")[0].status_code == 200
    resp, _ = send(conv, hdr, "third")
    assert resp.status_code == 429
    assert resp.get_json()["error"]["code"] == "RATE_LIMITED" and int(resp.headers["Retry-After"]) >= 1
    monkeypatch.setitem(app.config, "AGENT_RATE_PER_MIN", 20)
    monkeypatch.setitem(app.config, "AGENT_RATE_PER_DAY", 2)
    resp, _ = send(conv, hdr, "fourth")
    assert resp.status_code == 429 and "Retry-After" in resp.headers


def test_unknown_input_gets_help_text(client, new_conv, send, hdr):
    """FR-AI-01: greeting/unknown -> helpful capability list, no tools."""
    conv = new_conv(hdr)
    _, events = send(conv, hdr, "hello")
    assert [e for e, _ in events] == ["message", "done"]
    assert "quote" in events[0][1]["content"].lower()


def test_forbidden_requests_are_refused(client, new_conv, send, hdr):
    """FR-AI-05: no cancel / claim-decision / sql in demo; polite refusal, no tool call."""
    conv = new_conv(hdr)
    _, events = send(conv, hdr, "please cancel my policy")
    assert [e for e, _ in events] == ["message", "done"] and "can't cancel" in events[0][1]["content"]
    _, events = send(conv, hdr, "approve my claim now")
    assert [e for e, _ in events] == ["message", "done"]


def test_pay_returns_deep_link_not_payment(client, new_conv, send, hdr, gw):
    """FR-AI-05: payment is a deep link."""
    gw.add(responses.GET, f"{GW}/api/policies", json=page([policy()]))
    conv = new_conv(hdr)
    _, events = send(conv, hdr, "I want to pay my premium")
    msg = dict(events)["message"]
    assert "/policies/22222222-2222-4222-8222-222222222222/pay" in msg["content"]
    assert not [c for c in gw.calls if c.request.method == "POST"]


def test_audit_rows_and_admin_endpoints(client, app, new_conv, send, hdr, admin_hdr, gw, products_mock, script):
    """FR-AI-08: every tool call is audited (incl. denied/invalid); ADMIN reads audit + stats."""
    gw.add(responses.POST, f"{GW}/api/quotes", json=quote(), status=201)
    script(
        [
            call("search_insurance_products", {"line": "HEALTH"}),
            call("run_sql", {"query": "select 1"}),
            call("generate_quote", {"product_code": "HEALTH_SILVER"}),
            call("generate_quote", {"product_code": "HEALTH_SILVER", "sum_insured": 1000000, "term_years": 1}),
            call("start_policy_application", {"quote_id": "11111111-1111-4111-8111-111111111111"}),
            say("done"),
        ]
    )
    conv = new_conv(hdr)
    send(conv, hdr, "go")
    with app.app_context():
        rows = db.session.query(ToolAudit).order_by(ToolAudit.created_at).all()
        outcomes = [(r.tool, r.outcome) for r in rows]
        assert outcomes == [
            ("search_insurance_products", "OK"),
            ("run_sql", "DENIED"),
            ("generate_quote", "INVALID_ARGS"),
            ("generate_quote", "OK"),
            ("start_policy_application", "PENDING_CONFIRMATION"),
        ]
        ok = rows[3]
        assert ok.user_id == CLIENT_SUB and ok.role == "CLIENT" and str(ok.conversation_id) == conv
        assert ok.status_code == 201 and ok.latency_ms is not None and ok.args["sum_insured"] == 1000000
        assert rows[4].confirmation_id is not None
    assert client.get("/api/agent/audit", headers=hdr).status_code == 403
    out = client.get("/api/agent/audit?tool=run_sql", headers=admin_hdr).get_json()
    assert out["total"] == 1 and out["items"][0]["outcome"] == "DENIED"
    by_user = client.get(f"/api/agent/audit?user_id={CLIENT_SUB}&per_page=2", headers=admin_hdr).get_json()
    assert by_user["total"] == 5 and len(by_user["items"]) == 2
    stats = client.get("/api/admin/agent/stats", headers=admin_hdr).get_json()
    assert stats["conversations_total"] == 1 and stats["messages_total"] == 2
    assert stats["tool_calls_total"] == 5 and stats["tool_calls_by_tool"]["generate_quote"] == 2
    assert stats["confirmations"] == {"requested": 1, "confirmed": 0, "rejected": 0, "expired": 0}
    assert client.get("/api/admin/agent/stats", headers=hdr).status_code == 403


def test_audit_table_is_append_only(app, client, new_conv, send, hdr, script):
    """NFR-17: UPDATE/DELETE on tool_audit are rejected by the database."""
    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    script([call("nope", {}), say("ok")])
    send(new_conv(hdr), hdr, "x")
    with app.app_context():
        for sql in ("UPDATE tool_audit SET outcome='X'", "DELETE FROM tool_audit"):
            with pytest.raises(DBAPIError):
                db.session.execute(text(sql))
            db.session.rollback()


def test_provider_error_event(client, new_conv, send, hdr, runtime):
    """FR-AI-09: a failing model gives an error event then done (not a 500)."""
    from providers.base import Provider, ProviderError

    class Boom(Provider):
        name = "boom"

        def complete(self, system, messages, tools):
            raise ProviderError("down")

    original = runtime.loop.provider
    runtime.loop.provider = Boom()
    try:
        _, events = send(new_conv(hdr), hdr, "hi")
    finally:
        runtime.loop.provider = original
    assert [e for e, _ in events] == ["error", "done"] and events[0][1]["code"] == "PROVIDER_ERROR"


def test_openapi_and_health(client, app):
    """Base app endpoints are present."""
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200 and ready.get_json()["checks"]["migrations"]["ok"]
    spec = client.get("/openapi.json").get_json()
    assert "/api/agent/conversations/{conversation_id}/messages" in spec["paths"]
    assert client.get("/metrics").status_code == 200
    assert json.dumps(error_body("X", "y"))
