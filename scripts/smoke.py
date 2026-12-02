#!/usr/bin/env python3
"""End-to-end smoke test through the gateway (skill.md §12).

Register -> profile -> KYC upload -> admin verifies -> quote -> accept -> apply ->
pay (simulated) -> policy ACTIVE -> claim -> admin approves -> claim SETTLED.

Usage: python scripts/smoke.py [--base-url http://localhost:8080]
Admin credentials are read from BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD
(environment, or the repo's .env file).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
# Smallest valid PNG (1x1 pixel) for the KYC upload.
PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


# The gateway limits /api/agent/ to about 2 requests per second per IP (see api-gateway/nginx.conf).
AGENT_PACE_SECONDS = 0.6


class SmokeFailure(Exception):
    pass


def env_value(key: str) -> str | None:
    if os.getenv(key):
        return os.getenv(key)
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1].strip()
    return None


class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.session = requests.Session()
        self.token: str | None = None

    def call(self, method: str, path: str, expect: int | tuple[int, ...] = 200, **kwargs):
        if path.startswith("/api/agent/"):
            time.sleep(AGENT_PACE_SECONDS)
        headers = kwargs.pop("headers", {})
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        resp = self.session.request(method, self.base + path, headers=headers, timeout=20, **kwargs)
        expected = (expect,) if isinstance(expect, int) else expect
        if resp.status_code not in expected:
            raise SmokeFailure(f"{method} {path} -> {resp.status_code} (expected {expected}): {resp.text[:400]}")
        return resp.json() if resp.content and "json" in resp.headers.get("Content-Type", "") else None

    def login(self, email: str, password: str) -> dict:
        body = self.call("POST", "/api/auth/login", json={"email": email, "password": password})
        self.token = body["access_token"]
        return body["user"]


def step(n: int, text: str) -> None:
    sys.stdout.write(f"[{n:02d}] {text}\n")
    sys.stdout.flush()


def poll(fn, until, what: str, timeout: float = 30.0):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = fn()
        if until(last):
            return last
        time.sleep(1)
    raise SmokeFailure(f"timed out waiting for {what}; last value: {last}")


def sse_events(api: Api, path: str, body: dict) -> list[tuple[str, dict]]:
    """POSTs to a server-sent-events endpoint and returns (event, data) pairs until the stream ends."""
    import json

    time.sleep(AGENT_PACE_SECONDS)
    headers = {"Authorization": f"Bearer {api.token}", "Accept": "text/event-stream"}
    resp = api.session.post(api.base + path, json=body, headers=headers, stream=True, timeout=60)
    if resp.status_code != 200:
        raise SmokeFailure(f"POST {path} -> {resp.status_code}: {resp.text[:300]}")
    events: list[tuple[str, dict]] = []
    name = "message"
    for raw in resp.iter_lines(decode_unicode=True):
        if raw is None:
            continue
        if raw.startswith("event:"):
            name = raw[6:].strip()
        elif raw.startswith("data:"):
            events.append((name, json.loads(raw[5:].strip())))
    return events


def run_assistant(client: Api, step_no: int) -> None:
    """The AI assistant (demo mode needs no API key): quote, then a confirmed application."""
    info = client.call("GET", "/api/agent/info")
    step(step_no, f"assistant online (mode={info['mode']}, {len(info['suggested_prompts'])} suggested prompts)")

    conv = client.call("POST", "/api/agent/conversations", 201, json={})
    path = f"/api/agent/conversations/{conv['id']}/messages"
    events = sse_events(client, path, {"content": "I want health insurance for myself with coverage of 10 lakhs"})
    names = [n for n, _ in events]
    tools = [d["tool"] for n, d in events if n == "tool_status" and d["state"] == "done"]
    final = next((d for n, d in events if n == "message"), None)
    if names[-1] != "done" or final is None:
        raise SmokeFailure(f"assistant stream incomplete: {names}")
    kinds = [c["type"] for c in final["cards"]]
    if "generate_quote" not in tools or "quote" not in kinds:
        raise SmokeFailure(f"expected a quote via the tools, got tools={tools} cards={kinds}")
    quote_card = next(c for c in final["cards"] if c["type"] == "quote")["quote"]
    step(step_no + 1, f"assistant used {tools} and showed a quote card ({quote_card['premium']['amount']} paise)")

    before = len(client.call("GET", "/api/policies?per_page=100")["items"])
    events = sse_events(client, path, {"content": "Yes, apply for this quote"})
    confirm = next((d for n, d in events if n == "confirmation_required"), None)
    if confirm is None:
        raise SmokeFailure(f"assistant did not ask for confirmation: {[n for n, _ in events]}")
    mid = len(client.call("GET", "/api/policies?per_page=100")["items"])
    if mid != before:
        raise SmokeFailure("the assistant created a policy BEFORE the user confirmed")
    step(step_no + 2, f"assistant asked for confirmation and created nothing yet ({confirm['tool']})")

    result = client.call("POST", f"/api/agent/actions/{confirm['action_id']}/confirm", 200, json={})
    after = len(client.call("GET", "/api/policies?per_page=100")["items"])
    if result["status"] != "EXECUTED" or after != before + 1:
        raise SmokeFailure(f"confirm did not create exactly one policy: {result['status']} {result['summary']}")
    client.call("POST", f"/api/agent/actions/{confirm['action_id']}/confirm", 409, json={})
    step(step_no + 3, f"confirmed: policy created ({result['summary']}); replaying the confirmation is refused")

    history = client.call("GET", f"/api/agent/conversations/{conv['id']}")
    if len(history["messages"]) < 4:
        raise SmokeFailure("conversation history was not persisted")
    step(step_no + 4, f"conversation history persisted ({len(history['messages'])} messages)")


def run(base: str) -> None:
    admin_email, admin_password = env_value("BOOTSTRAP_ADMIN_EMAIL"), env_value("BOOTSTRAP_ADMIN_PASSWORD")
    if not admin_email or not admin_password:
        raise SmokeFailure("BOOTSTRAP_ADMIN_EMAIL / BOOTSTRAP_ADMIN_PASSWORD not set")

    gw = requests.get(f"{base}/healthz", timeout=5)
    step(1, f"gateway /healthz -> {gw.status_code}")
    if requests.get(f"{base}/internal/users/x", timeout=5).status_code != 404:
        raise SmokeFailure("/internal is reachable through the gateway")

    client, admin = Api(base), Api(base)
    admin.login(admin_email, admin_password)
    step(2, "admin logged in")

    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    password = "Maple-Harbor-Lantern-77"
    client.call(
        "POST", "/api/auth/register", 201, json={"email": email, "password": password, "full_name": "Ravi Kumar"}
    )
    user = client.login(email, password)
    cid = user["id"]
    step(3, f"client registered and logged in ({email})")

    client.call(
        "POST",
        "/api/customers",
        201,
        json={
            "full_name": "Ravi Kumar",
            "email": email,
            "phone": "+919876543210",
            "date_of_birth": "1990-04-15",
            "gender": "MALE",
            "smoker": False,
            "annual_income_band": "10L_25L",
            "occupation": "Engineer",
            "address": {"line1": "12 MG Road", "city": "Bengaluru", "state": "Karnataka", "pincode": "560001"},
        },
    )
    client.call(
        "POST",
        f"/api/customers/{cid}/documents",
        201,
        data={"doc_type": "PAN"},
        files={"file": ("pan.png", PNG_1X1, "image/png")},
    )
    admin.call("PUT", f"/api/customers/{cid}/kyc", 200, json={"status": "VERIFIED", "reason": "smoke test"})
    step(4, "profile created, KYC document uploaded, KYC verified by admin")

    products = client.call("GET", "/api/products?line=HEALTH")
    items = products["items"] if isinstance(products, dict) else products
    product = items[0]
    term = product["term_options_years"][0]
    sum_insured = max(product["min_sum_insured"]["amount"], 50_000_000)  # Rs 5 lakh
    sum_insured = min(sum_insured, product["max_sum_insured"]["amount"])
    quote = client.call(
        "POST",
        "/api/quotes",
        201,
        json={
            "product_code": product["code"],
            "sum_insured": {"amount": sum_insured, "currency": "INR"},
            "term_years": term,
            "risk_inputs": {"smoker": False},
        },
    )
    step(
        5, f"quote {quote['id']} for {product['code']}: premium {quote['premium']['amount']} paise, {quote['decision']}"
    )
    if quote["decision"] != "ELIGIBLE":
        raise SmokeFailure(f"expected an ELIGIBLE quote, got {quote['decision']} {quote.get('decision_reasons')}")

    client.call("POST", f"/api/quotes/{quote['id']}/accept", 200)
    policy = client.call("POST", "/api/policies", 201, json={"quote_id": quote["id"]})
    step(6, f"quote accepted; policy {policy['id']} is {policy['status']}")

    key = str(uuid.uuid4())
    pay_body = {"policy_id": policy["id"], "payment_token": "tok_success", "brand": "VISA", "last4": "4242"}
    payment = client.call("POST", "/api/payments", (200, 201), json=pay_body, headers={"Idempotency-Key": key})
    replay = client.call("POST", "/api/payments", 200, json=pay_body, headers={"Idempotency-Key": key})
    if replay["id"] != payment["id"]:
        raise SmokeFailure("idempotent replay returned a different payment")
    step(7, f"payment {payment['id']} {payment['status']} (idempotent replay returned the same payment)")

    active = poll(
        lambda: client.call("GET", f"/api/policies/{policy['id']}"),
        lambda p: p["status"] == "ACTIVE",
        "policy activation via payment.succeeded",
    )
    step(8, f"policy ACTIVE: {active['policy_number']} ({active['start_date']} to {active['end_date']})")

    claim = client.call(
        "POST",
        "/api/claims",
        201,
        json={
            "policy_id": policy["id"],
            "claim_type": "HOSPITALIZATION",
            "incident_date": date.today().isoformat(),
            "description": "Smoke test: two nights in hospital.",
            "claimed_amount": {"amount": 2_500_000, "currency": "INR"},
        },
    )
    step(9, f"claim {claim['claim_number']} {claim['status']}")

    admin.call("PUT", f"/api/claims/{claim['id']}/status", 200, json={"status": "UNDER_REVIEW", "comment": "reviewing"})
    admin.call(
        "PUT",
        f"/api/claims/{claim['id']}/status",
        200,
        json={"status": "APPROVED", "comment": "approved", "approved_amount": {"amount": 2_000_000, "currency": "INR"}},
    )
    settled = poll(
        lambda: client.call("GET", f"/api/claims/{claim['id']}"),
        lambda c: c["status"] == "SETTLED",
        "claim settlement via claim.approved -> payout.succeeded",
    )
    step(10, f"claim {settled['claim_number']} SETTLED")

    for area in ("identity", "customers", "policies", "quotes", "claims", "billing"):
        admin.call("GET", f"/api/admin/{area}/stats")
    step(11, "admin stats reachable for all six services")

    run_assistant(client, 12)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.getenv("GATEWAY_URL", "http://localhost:8080"))
    args = parser.parse_args(argv)
    # Assistant replies contain the rupee sign; never let a narrow console encoding crash the run.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        run(args.base_url)
    except (SmokeFailure, requests.RequestException, KeyError, IndexError, TypeError) as exc:
        sys.stdout.write(f"SMOKE FAILED: {exc!r}\n")
        return 1
    sys.stdout.write("SMOKE PASSED\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
