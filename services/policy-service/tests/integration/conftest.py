from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
import responses
from flask_migrate import upgrade
from sqlalchemy import insert, select

from app import MIGRATIONS_DIR, create_app
from app.clients import clear_assignment_cache, reset_clients
from app.extensions import db
from app.models import Policy, Product
from insureflow_common.testing import auth_header, ensure_database, reset_database, truncate_all

from ..conftest import CUSTOMER_URL, QUOTE_URL

CLIENT_ID = str(uuid.uuid4())
OTHER_CLIENT_ID = str(uuid.uuid4())
AGENT_ID = str(uuid.uuid4())
ADMIN_ID = str(uuid.uuid4())


@pytest.fixture(scope="session")
def app(config):
    ensure_database(config["SQLALCHEMY_DATABASE_URI"])
    application = create_app(config)
    with application.app_context():
        reset_database(db)
        upgrade(directory=MIGRATIONS_DIR)
        # The catalogue is seeded by migration 0002; keep a copy to restore after each test's TRUNCATE.
        seeded = [
            {c.name: getattr(p, c.name) for c in Product.__table__.columns}
            for p in db.session.execute(select(Product)).scalars()
        ]
        db.session.remove()
    application.config["_SEEDED_PRODUCTS"] = seeded
    yield application
    with application.app_context():
        db.engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(app):
    with app.app_context():
        reset_clients()
        clear_assignment_cache()
    yield
    with app.app_context():
        db.session.remove()
        truncate_all(db)
        with db.engine.begin() as conn:
            conn.execute(insert(Product.__table__), app.config["_SEEDED_PRODUCTS"])


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def peers():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield rsps


def client_headers(sub: str = CLIENT_ID):
    return auth_header(sub, "CLIENT")


def admin_headers():
    return auth_header(ADMIN_ID, "ADMIN")


def agent_headers(sub: str = AGENT_ID):
    return auth_header(sub, "AGENT")


def service_headers():
    return auth_header("billing-service", "SERVICE")


def make_quote(
    *,
    customer_id: str = CLIENT_ID,
    status: str = "ACCEPTED",
    decision: str = "ELIGIBLE",
    product_code: str = "HEALTH_SILVER",
    product_line: str = "HEALTH",
    valid_until: datetime | None = None,
    quote_id: str | None = None,
) -> dict:
    return {
        "id": quote_id or str(uuid.uuid4()),
        "customer_id": customer_id,
        "product_code": product_code,
        "product_line": product_line,
        "sum_insured": {"amount": 50_000_000, "currency": "INR"},
        "term_years": 1,
        "premium": {"amount": 1_250_000, "currency": "INR"},
        "breakdown": [{"factor": "base_rate", "label": "Base rate", "value": "0.025", "effect": "x1.00"}],
        "decision": decision,
        "decision_reasons": [] if decision == "ELIGIBLE" else ["SUM_INSURED_ABOVE_AUTO_LIMIT"],
        "status": status,
        "valid_until": (valid_until or datetime.now(UTC) + timedelta(days=7)).isoformat().replace("+00:00", "Z"),
        "risk_inputs": {},
        "rule_version": 1,
    }


def make_summary(customer_id: str = CLIENT_ID, kyc_status: str = "VERIFIED", assigned_agent_id: str | None = None):
    return {
        "id": customer_id,
        "full_name": "Asha Rao",
        "email": "asha@example.com",
        "kyc_status": kyc_status,
        "date_of_birth": "1992-04-10",
        "age": 34,
        "gender": "FEMALE",
        "smoker": False,
        "annual_income_band": "10L_25L",
        "occupation": "Engineer",
        "assigned_agent_id": assigned_agent_id,
    }


def mock_quote(peers, quote: dict, status: int = 200):
    peers.add(responses.GET, f"{QUOTE_URL}/internal/quotes/{quote['id']}", json=quote, status=status)


def mock_convert(peers, quote_id: str, status: int = 200):
    peers.add(responses.POST, f"{QUOTE_URL}/internal/quotes/{quote_id}/convert", json={}, status=status)


def mock_summary(peers, summary: dict | None, customer_id: str = CLIENT_ID, status: int = 200):
    url = f"{CUSTOMER_URL}/internal/customers/{customer_id}/summary"
    if summary is None:
        peers.add(responses.GET, url, json={"error": {"code": "NOT_FOUND"}}, status=404)
    else:
        peers.add(responses.GET, url, json=summary, status=status)


@pytest.fixture()
def make_policy(app):
    """Insert a policy row directly (bypassing peers) for lifecycle tests."""

    def _make(status: str = "PENDING_PAYMENT", customer_id: str = CLIENT_ID, **overrides) -> str:
        with app.app_context():
            fields = {
                "customer_id": uuid.UUID(customer_id),
                "quote_id": uuid.uuid4(),
                "product_code": "HEALTH_SILVER",
                "product_name": "Health Silver",
                "product_line": "HEALTH",
                "status": status,
                "sum_insured_amount": 50_000_000,
                "premium_amount": 1_250_000,
                "currency": "INR",
                "term_years": 1,
                "decision": "ELIGIBLE",
                "decision_reasons": [],
            }
            fields.update(overrides)
            policy = Policy(**fields)
            db.session.add(policy)
            db.session.commit()
            return str(policy.id)

    return _make
