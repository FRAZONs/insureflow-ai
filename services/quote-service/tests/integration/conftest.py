from __future__ import annotations

import uuid
from datetime import date

import pytest
import responses
from flask_migrate import upgrade

from app import MIGRATIONS_DIR, create_app
from app.extensions import db
from insureflow_common.testing import auth_header, ensure_database, reset_database, truncate_all

from ..conftest import CUSTOMER_URL, POLICY_URL


def _money(rupees: int) -> dict:
    return {"amount": rupees * 100, "currency": "INR"}


PRODUCTS = {
    "HEALTH_SILVER": {
        "line": "HEALTH",
        "min": 100_000,
        "max": 10_000_000,
        "terms": [1, 2, 3],
        "ages": (18, 65),
    },
    "LIFE_TERM": {"line": "LIFE", "min": 1_000_000, "max": 50_000_000, "terms": [10, 20, 30], "ages": (18, 60)},
    "MOTOR_CAR": {"line": "MOTOR", "min": 50_000, "max": 5_000_000, "terms": [1], "ages": (18, 80)},
    "TRAVEL_GLOBAL": {"line": "TRAVEL", "min": 100_000, "max": 5_000_000, "terms": [1], "ages": (0, 80)},
}


def product_body(code: str, *, is_active: bool = True) -> dict:
    spec = PRODUCTS[code]
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, code)),
        "code": code,
        "name": code.replace("_", " ").title(),
        "line": spec["line"],
        "description": "test product",
        "min_sum_insured": _money(spec["min"]),
        "max_sum_insured": _money(spec["max"]),
        "term_options_years": spec["terms"],
        "min_entry_age": spec["ages"][0],
        "max_entry_age": spec["ages"][1],
        "features": ["cashless"],
        "exclusions": ["war"],
        "is_active": is_active,
    }


def dob_for_age(age: int) -> str:
    """A date of birth giving exactly ``age`` completed years today (Jan 1st birthday)."""
    return date(date.today().year - age, 1, 1).isoformat()


@pytest.fixture(scope="session")
def app(config):
    ensure_database(config["SQLALCHEMY_DATABASE_URI"])
    application = create_app(config)
    with application.app_context():
        reset_database(db)
        upgrade(directory=MIGRATIONS_DIR)
    yield application
    with application.app_context():
        db.engine.dispose()


@pytest.fixture(autouse=True)
def _clean_state(app):
    # Fresh circuit breakers and product cache per test.
    app.extensions.pop("quote_peer_clients", None)
    app.extensions.pop("quote_product_cache", None)
    yield
    with app.app_context():
        db.session.remove()
        truncate_all(db)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def peers():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield rsps


@pytest.fixture()
def customer_id():
    return str(uuid.uuid4())


@pytest.fixture()
def client_headers(customer_id):
    return auth_header(customer_id, "CLIENT")


@pytest.fixture()
def admin_headers():
    return auth_header(str(uuid.uuid4()), "ADMIN")


def mock_product(rsps, code: str, *, status: int = 200, is_active: bool = True):
    url = f"{POLICY_URL}/internal/products/{code}"
    if status == 200:
        return rsps.get(url, json=product_body(code, is_active=is_active))
    return rsps.get(url, json={"error": {"code": "X"}}, status=status)


def mock_customer(rsps, customer_id: str, *, status: int = 200, age: int = 30, smoker: bool = False, **extra):
    url = f"{CUSTOMER_URL}/internal/customers/{customer_id}/summary"
    if status != 200:
        return rsps.get(url, json={"error": {"code": "X"}}, status=status)
    body = {
        "id": customer_id,
        "full_name": "Asha Rao",
        "email": "asha@example.com",
        "kyc_status": "VERIFIED",
        "date_of_birth": dob_for_age(age),
        "age": age,
        "gender": "FEMALE",
        "smoker": smoker,
        "annual_income_band": "10L_25L",
        "occupation": None,
        "assigned_agent_id": None,
        **extra,
    }
    return rsps.get(url, json=body)


def quote_request(code: str = "HEALTH_SILVER", rupees: int = 500_000, term: int = 1, **risk) -> dict:
    return {"product_code": code, "sum_insured": _money(rupees), "term_years": term, "risk_inputs": risk}


@pytest.fixture()
def make_quote(client, peers, customer_id, client_headers):
    """Create a quote for the default customer with both peers healthy."""

    def _make(code: str = "HEALTH_SILVER", rupees: int = 500_000, term: int = 1, age: int = 30, **risk):
        mock_product(peers, code)
        mock_customer(peers, customer_id, age=age)
        resp = client.post("/api/quotes", json=quote_request(code, rupees, term, **risk), headers=client_headers)
        assert resp.status_code == 201, resp.get_json()
        return resp.get_json()

    return _make
