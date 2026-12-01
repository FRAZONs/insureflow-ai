from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import requests
import responses

from app.extensions import db
from app.models import Quote
from insureflow_common.auth import undeclared_routes
from insureflow_common.testing import auth_header

from .conftest import dob_for_age, mock_customer, mock_product, quote_request

DISCLAIMER = "Demonstration pricing. Not an actuarial quotation."


def test_every_route_declares_access(app):
    """skill.md §10: deny by default; no undeclared routes."""
    assert undeclared_routes(app) == []


# --------------------------------------------------------------------------- create


def test_create_quote_prefills_from_profile(client, peers, customer_id, client_headers):
    """FR-QUO-01/02/03/05/08: priced, underwritten, OPEN for 30 days, breakdown + disclaimer."""
    mock_product(peers, "HEALTH_SILVER")
    mock_customer(peers, customer_id, age=30, smoker=False)
    resp = client.post("/api/quotes", json=quote_request(), headers=client_headers)
    assert resp.status_code == 201
    body = resp.get_json()
    assert resp.headers["Location"].endswith(f"/api/quotes/{body['id']}")
    assert body["customer_id"] == customer_id
    assert body["premium"] == {"amount": 750000, "currency": "INR"}
    assert body["sum_insured"] == {"amount": 50_000_000, "currency": "INR"}
    assert body["decision"] == "ELIGIBLE" and body["decision_reasons"] == []
    assert body["status"] == "OPEN" and body["rule_version"] == 1
    assert body["profile_unverified"] is False
    assert body["disclaimer"] == DISCLAIMER
    assert body["risk_inputs"]["age"] == 30 and body["risk_inputs"]["gender"] == "FEMALE"
    assert [b["factor"] for b in body["breakdown"]] == ["base_rate", "age_band", "smoker", "term_discount", "total"]
    valid_until = datetime.strptime(body["valid_until"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert timedelta(days=29, hours=23) < valid_until - datetime.now(UTC) <= timedelta(days=30)


def test_request_inputs_override_profile(client, peers, customer_id, client_headers):
    """FR-QUO-01: explicit risk inputs win over the prefilled profile."""
    mock_product(peers, "HEALTH_SILVER")
    mock_customer(peers, customer_id, age=30, smoker=False)
    resp = client.post("/api/quotes", json=quote_request(smoker=True), headers=client_headers)
    body = resp.get_json()
    assert body["risk_inputs"]["smoker"] is True
    assert body["premium"]["amount"] == 975000  # 7,500 x 1.30


def test_customer_down_degrades_to_request_inputs(client, peers, customer_id, client_headers):
    """ARCHITECTURE §4.1: customer-service down -> quote still created, profile_unverified=true."""
    mock_product(peers, "HEALTH_SILVER")
    mock_customer(peers, customer_id, status=503)
    resp = client.post("/api/quotes", json=quote_request(date_of_birth=dob_for_age(40)), headers=client_headers)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["profile_unverified"] is True and body["risk_inputs"]["age"] == 40


def test_customer_connection_error_degrades(client, peers, customer_id, client_headers):
    """ARCHITECTURE §4.1: connection failure is also degraded, not a 5xx."""
    mock_product(peers, "HEALTH_SILVER")
    peers.get(
        f"http://customer-service.test:5002/internal/customers/{customer_id}/summary",
        body=requests.ConnectionError("down"),
    )
    resp = client.post("/api/quotes", json=quote_request(date_of_birth=dob_for_age(30)), headers=client_headers)
    assert resp.status_code == 201 and resp.get_json()["profile_unverified"] is True


def test_customer_down_and_age_unknown_is_400(client, peers, customer_id, client_headers):
    """FR-QUO-01: without a profile, date_of_birth must be provided."""
    mock_product(peers, "HEALTH_SILVER")
    mock_customer(peers, customer_id, status=503)
    resp = client.post("/api/quotes", json=quote_request(), headers=client_headers)
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "RISK_INPUT_REQUIRED"


def test_missing_profile_is_unverified(client, peers, customer_id, client_headers):
    """FR-QUO-01: no customer profile (404) -> request inputs, flagged unverified."""
    mock_product(peers, "HEALTH_SILVER")
    mock_customer(peers, customer_id, status=404)
    resp = client.post("/api/quotes", json=quote_request(date_of_birth=dob_for_age(30)), headers=client_headers)
    assert resp.status_code == 201 and resp.get_json()["profile_unverified"] is True


def test_future_date_of_birth_is_400(client, peers, customer_id, client_headers):
    mock_product(peers, "HEALTH_SILVER")
    mock_customer(peers, customer_id, status=404)
    future = (datetime.now(UTC) + timedelta(days=400)).date().isoformat()
    resp = client.post("/api/quotes", json=quote_request(date_of_birth=future), headers=client_headers)
    assert resp.status_code == 400


def test_policy_down_without_cache_is_503(client, peers, customer_id, client_headers):
    """ARCHITECTURE §4.1: product bounds unavailable and not cached -> 503."""
    mock_product(peers, "HEALTH_SILVER", status=503)
    resp = client.post("/api/quotes", json=quote_request(), headers=client_headers)
    assert resp.status_code == 503
    assert resp.get_json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert resp.headers["Retry-After"]


def test_product_served_from_cache_when_policy_down(app, client, peers, customer_id, client_headers):
    """ARCHITECTURE §4.1: product bounds are cached for 5 minutes."""
    first = mock_product(peers, "HEALTH_SILVER")
    mock_customer(peers, customer_id)
    assert client.post("/api/quotes", json=quote_request(), headers=client_headers).status_code == 201
    peers.replace(responses.GET, first.url, json={}, status=503)
    resp = client.post("/api/quotes", json=quote_request(), headers=client_headers)
    assert resp.status_code == 201
    assert first.call_count == 1


def test_stale_cache_used_when_refresh_fails(app, client, peers, customer_id, client_headers):
    """ARCHITECTURE §4.1: after the TTL, a failed refresh falls back to the cached product."""
    first = mock_product(peers, "HEALTH_SILVER")
    mock_customer(peers, customer_id)
    assert client.post("/api/quotes", json=quote_request(), headers=client_headers).status_code == 201
    app.extensions["quote_product_cache"].ttl = 0
    peers.replace(responses.GET, first.url, json={}, status=503)
    assert client.post("/api/quotes", json=quote_request(), headers=client_headers).status_code == 201


def test_unknown_or_inactive_product_is_422(client, peers, customer_id, client_headers):
    """FR-POL-02 / §5.2: unknown or inactive product -> 422 PRODUCT_NOT_AVAILABLE."""
    mock_product(peers, "HEALTH_SILVER", status=404)
    resp = client.post("/api/quotes", json=quote_request(), headers=client_headers)
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "PRODUCT_NOT_AVAILABLE"
    mock_product(peers, "LIFE_TERM", is_active=False)
    resp = client.post("/api/quotes", json=quote_request("LIFE_TERM", term=10), headers=client_headers)
    assert resp.status_code == 422


def test_unexpected_policy_status_is_503(client, peers, client_headers):
    mock_product(peers, "HEALTH_SILVER", status=400)
    assert client.post("/api/quotes", json=quote_request(), headers=client_headers).status_code == 503


def test_invalid_product_payload_is_503(client, peers, customer_id, client_headers):
    peers.get(
        "http://policy-service.test:5003/internal/products/HEALTH_SILVER",
        json={"code": "HEALTH_SILVER", "line": "HEALTH", "is_active": True},
    )
    mock_customer(peers, customer_id)
    assert client.post("/api/quotes", json=quote_request(), headers=client_headers).status_code == 503


def test_create_validation_errors(client, client_headers):
    """skill.md §11: strict schemas -> 400."""
    bad = [
        {**quote_request(), "sum_insured": {"amount": 1000.5, "currency": "INR"}},
        {**quote_request(), "sum_insured": {"amount": 1000, "currency": "USD"}},
        {**quote_request(), "unexpected": 1},
        {**quote_request(), "term_years": 0},
        {**quote_request(), "product_code": "bad code"},
        quote_request(destination_region="MARS"),
    ]
    for body in bad:
        resp = client.post("/api/quotes", json=body, headers=client_headers)
        assert resp.status_code == 400, body
        assert resp.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_create_requires_client_role(client):
    """skill.md §10: 401 without a token; AGENT/ADMIN cannot create in v1 (403)."""
    assert client.post("/api/quotes", json=quote_request()).status_code == 401
    for role in ("AGENT", "ADMIN"):
        resp = client.post("/api/quotes", json=quote_request(), headers=auth_header(str(uuid.uuid4()), role))
        assert resp.status_code == 403


def test_decline_when_outside_product_bounds(make_quote):
    """FR-QUO-04: age outside entry ages -> DECLINE with reason."""
    body = make_quote(age=70, term=5)
    assert body["decision"] == "DECLINE"
    assert body["decision_reasons"] == ["AGE_ABOVE_MAX_ENTRY_AGE", "TERM_NOT_OFFERED"]


def test_refer_above_auto_limit(make_quote):
    """FR-QUO-04: sum insured above INR 50 lakh -> REFER."""
    body = make_quote(rupees=6_000_000)
    assert body["decision"] == "REFER" and body["decision_reasons"] == ["SUM_INSURED_ABOVE_AUTO_LIMIT"]


def test_motor_and_travel_extras(make_quote):
    """FR-QUO-01/02: line-specific risk inputs are priced."""
    motor = make_quote("MOTOR_CAR", rupees=600_000, vehicle_age_years=4)
    assert motor["premium"]["amount"] == 1_320_000
    travel = make_quote("TRAVEL_GLOBAL", rupees=500_000, trip_days=10, destination_region="EUROPE", age=28)
    assert travel["premium"]["amount"] == 157_500


# --------------------------------------------------------------------------- read / list


def test_get_quote_ownership(client, make_quote, client_headers, admin_headers):
    """skill.md §10.4: own quote 200, others' 404, ADMIN 200, AGENT 403."""
    quote = make_quote()
    url = f"/api/quotes/{quote['id']}"
    resp = client.get(url, headers=client_headers)
    assert resp.status_code == 200 and resp.get_json()["disclaimer"] == DISCLAIMER
    other = client.get(url, headers=auth_header(str(uuid.uuid4()), "CLIENT"))
    assert other.status_code == 404 and other.get_json()["error"]["code"] == "QUOTE_NOT_FOUND"
    assert client.get(url, headers=admin_headers).status_code == 200
    assert client.get(url, headers=auth_header(str(uuid.uuid4()), "AGENT")).status_code == 403
    assert client.get(f"/api/quotes/{uuid.uuid4()}", headers=admin_headers).status_code == 404
    assert client.get(url).status_code == 401


def test_list_customer_quotes(client, make_quote, customer_id, client_headers, admin_headers):
    """FR-QUO-05: list own quotes with status filter; others' list is 404."""
    first = make_quote()
    make_quote()
    client.delete(f"/api/quotes/{first['id']}", headers=client_headers)
    resp = client.get(f"/api/quotes/customer/{customer_id}", headers=client_headers)
    assert resp.status_code == 200 and resp.get_json()["total"] == 2
    resp = client.get(f"/api/quotes/customer/{customer_id}?status=WITHDRAWN", headers=client_headers)
    assert [q["id"] for q in resp.get_json()["items"]] == [first["id"]]
    other = auth_header(str(uuid.uuid4()), "CLIENT")
    assert client.get(f"/api/quotes/customer/{customer_id}", headers=other).status_code == 404
    assert client.get(f"/api/quotes/customer/{customer_id}", headers=admin_headers).get_json()["total"] == 2
    bad = client.get(f"/api/quotes/customer/{customer_id}?status=NOPE", headers=client_headers)
    assert bad.status_code == 400


# --------------------------------------------------------------------------- lifecycle


def test_accept_quote(client, make_quote, client_headers):
    """FR-QUO-05: OPEN -> ACCEPTED; accepting twice is 409."""
    quote = make_quote()
    resp = client.post(f"/api/quotes/{quote['id']}/accept", headers=client_headers)
    assert resp.status_code == 200 and resp.get_json()["status"] == "ACCEPTED"
    assert resp.get_json()["accepted_at"]
    again = client.post(f"/api/quotes/{quote['id']}/accept", headers=client_headers)
    assert again.status_code == 409 and again.get_json()["error"]["code"] == "INVALID_QUOTE_STATUS"


def test_accept_declined_quote_is_422(client, make_quote, client_headers):
    """FR-QUO-04: a DECLINE quote cannot be accepted."""
    quote = make_quote(age=70)
    resp = client.post(f"/api/quotes/{quote['id']}/accept", headers=client_headers)
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "QUOTE_DECLINED"


def _backdate(app, quote_id):
    with app.app_context():
        quote = db.session.get(Quote, uuid.UUID(quote_id))
        quote.valid_until = datetime.now(UTC) - timedelta(minutes=1)
        db.session.commit()


def test_expired_quote_cannot_be_accepted(app, client, make_quote, customer_id, client_headers):
    """FR-QUO-05: quotes expire after valid_until."""
    quote = make_quote()
    _backdate(app, quote["id"])
    resp = client.post(f"/api/quotes/{quote['id']}/accept", headers=client_headers)
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "QUOTE_EXPIRED"
    assert client.get(f"/api/quotes/{quote['id']}", headers=client_headers).get_json()["status"] == "EXPIRED"


def test_list_marks_expired(app, client, make_quote, customer_id, client_headers):
    """FR-QUO-05: listing reflects expiry."""
    quote = make_quote()
    _backdate(app, quote["id"])
    resp = client.get(f"/api/quotes/customer/{customer_id}?status=EXPIRED", headers=client_headers)
    assert resp.get_json()["total"] == 1


def test_expire_due_job(app, make_quote):
    """FR-QUO-05: the expiry job is idempotent."""
    from app.services import quotes_service

    quote = make_quote()
    _backdate(app, quote["id"])
    with app.app_context():
        assert quotes_service.expire_due() == 1
        assert quotes_service.expire_due() == 0


def test_withdraw_quote(client, make_quote, client_headers):
    """FR-QUO-05: OPEN -> WITHDRAWN; withdrawing again is 409."""
    quote = make_quote()
    resp = client.delete(f"/api/quotes/{quote['id']}", headers=client_headers)
    assert resp.status_code == 200 and resp.get_json()["status"] == "WITHDRAWN"
    assert client.delete(f"/api/quotes/{quote['id']}", headers=client_headers).status_code == 409
    other = auth_header(str(uuid.uuid4()), "CLIENT")
    assert client.delete(f"/api/quotes/{quote['id']}", headers=other).status_code == 404


# --------------------------------------------------------------------------- compare


def test_compare_does_not_persist(app, client, peers, customer_id, client_headers):
    """FR-QUO-06: side-by-side premiums and decisions; nothing stored."""
    mock_product(peers, "HEALTH_SILVER")
    mock_product(peers, "LIFE_TERM")
    mock_customer(peers, customer_id, age=30)
    body = {
        "product_codes": ["HEALTH_SILVER", "LIFE_TERM"],
        "sum_insured": {"amount": 50_000_000, "currency": "INR"},
        "term_years": 1,
        "risk_inputs": {},
    }
    resp = client.post("/api/quotes/compare", json=body, headers=client_headers)
    assert resp.status_code == 200
    data = resp.get_json()
    assert [o["product_code"] for o in data["options"]] == ["HEALTH_SILVER", "LIFE_TERM"]
    assert data["options"][0]["decision"] == "ELIGIBLE"
    assert data["options"][1]["decision"] == "DECLINE"  # LIFE_TERM: SI below min, term 1 not offered
    assert data["options"][0]["coverage"]["features"] == ["cashless"]
    assert data["disclaimer"] == DISCLAIMER and data["rule_version"] == 1
    with app.app_context():
        assert db.session.query(Quote).count() == 0


def test_compare_any_user_and_validation(client, peers, admin_headers):
    """FR-QUO-06: any authenticated user; 2-4 product codes."""
    mock_product(peers, "HEALTH_SILVER")
    mock_product(peers, "TRAVEL_GLOBAL")
    body = {
        "product_codes": ["HEALTH_SILVER", "TRAVEL_GLOBAL"],
        "sum_insured": {"amount": 50_000_000, "currency": "INR"},
        "term_years": 1,
        "risk_inputs": {"date_of_birth": dob_for_age(45)},
    }
    resp = client.post("/api/quotes/compare", json=body, headers=admin_headers)
    assert resp.status_code == 200 and resp.get_json()["profile_unverified"] is True
    agent = auth_header(str(uuid.uuid4()), "AGENT")
    assert client.post("/api/quotes/compare", json=body, headers=agent).status_code == 200
    body["product_codes"] = ["HEALTH_SILVER"]
    assert client.post("/api/quotes/compare", json=body, headers=admin_headers).status_code == 400
    assert client.post("/api/quotes/compare", json=body).status_code == 401


# --------------------------------------------------------------------------- pricing rules


def test_pricing_rules_admin_only(client, admin_headers, client_headers):
    """FR-QUO-02: ADMIN can read the versioned rule set."""
    resp = client.get("/api/pricing-rules", headers=admin_headers)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["rule_version"] == 1 and body["base_rate_paise_per_1000_inr_per_year"]["HEALTH"] == 1500
    assert client.get("/api/pricing-rules", headers=client_headers).status_code == 403
