from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
import responses
from flask_migrate import upgrade

from app import MIGRATIONS_DIR, create_app
from app.extensions import db
from insureflow_common.testing import auth_header, ensure_database, reset_database, truncate_all

from ..conftest import POLICY_URL

SUM_INSURED = 50_000_000  # Rs 5,00,000 in paise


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
def _clean_tables(app):
    yield
    # Fresh HTTP client (and circuit breaker) per test.
    app.extensions.pop("claims_policy_client", None)
    with app.app_context():
        db.session.remove()
        truncate_all(db)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def customer_id():
    return str(uuid.uuid4())


@pytest.fixture()
def client_headers(customer_id):
    return auth_header(customer_id, "CLIENT")


@pytest.fixture()
def admin_headers():
    return auth_header(str(uuid.uuid4()), "ADMIN")


@pytest.fixture()
def mocked():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield rsps


def today() -> date:
    return datetime.now(UTC).date()


def policy_payload(policy_id, customer_id, *, status="ACTIVE", sum_insured=SUM_INSURED, start=None, end=None):
    start = start or today() - timedelta(days=100)
    end = end or today() + timedelta(days=265)
    return {
        "id": str(policy_id),
        "policy_number": "IF-HEALTH-2026-000123",
        "customer_id": str(customer_id),
        "product_code": "HEALTH_SILVER",
        "product_line": "HEALTH",
        "status": status,
        "sum_insured": {"amount": sum_insured, "currency": "INR"},
        "premium": {"amount": 1_250_000, "currency": "INR"},
        "term_years": 1,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "quote_id": str(uuid.uuid4()),
    }


@pytest.fixture()
def policy_id():
    return str(uuid.uuid4())


@pytest.fixture()
def mock_policy(mocked, policy_id, customer_id):
    def _mock(**kwargs):
        mocked.add(
            responses.GET,
            f"{POLICY_URL}/internal/policies/{policy_id}",
            json=policy_payload(policy_id, kwargs.pop("owner", customer_id), **kwargs),
        )

    return _mock


def claim_body(policy_id, amount=1_000_000, **overrides):
    body = {
        "policy_id": str(policy_id),
        "claim_type": "HOSPITALIZATION",
        "incident_date": (today() - timedelta(days=5)).isoformat(),
        "description": "Admitted to hospital for three days with fever.",
        "claimed_amount": {"amount": amount, "currency": "INR"},
    }
    body.update(overrides)
    return body


@pytest.fixture()
def submit(client, client_headers, policy_id, mock_policy):
    def _submit(amount=1_000_000, headers=None, **overrides):
        return client.post(
            "/api/claims", json=claim_body(policy_id, amount, **overrides), headers=headers or client_headers
        )

    return _submit


@pytest.fixture()
def set_status(client, admin_headers):
    def _set(claim_id, status, **extra):
        return client.put(f"/api/claims/{claim_id}/status", json={"status": status, **extra}, headers=admin_headers)

    return _set
