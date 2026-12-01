from __future__ import annotations

import uuid

import pytest
import responses
from flask_migrate import upgrade

from app import MIGRATIONS_DIR, create_app
from app.extensions import db
from insureflow_common.testing import auth_header, ensure_database, reset_database, truncate_all

from ..conftest import POLICY_URL

PREMIUM = 1_250_000  # INR 12,500.00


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


def policy_body(policy_id: str, customer_id: str, status: str = "PENDING_PAYMENT", premium: int = PREMIUM) -> dict:
    return {
        "id": policy_id,
        "policy_number": None,
        "customer_id": customer_id,
        "product_code": "HEALTH_SILVER",
        "product_line": "HEALTH",
        "status": status,
        "sum_insured": {"amount": 50_000_000, "currency": "INR"},
        "premium": {"amount": premium, "currency": "INR"},
        "term_years": 1,
        "start_date": None,
        "end_date": None,
        "quote_id": str(uuid.uuid4()),
    }


@pytest.fixture()
def policy(mocked, customer_id):
    """A PENDING_PAYMENT policy owned by ``customer_id``, served by the mocked policy-service."""
    policy_id = str(uuid.uuid4())
    mocked.get(f"{POLICY_URL}/internal/policies/{policy_id}", json=policy_body(policy_id, customer_id))
    return policy_id


@pytest.fixture()
def pay(client, client_headers):
    def _pay(policy_id, token="tok_success", key=None, headers=None, **extra):
        hdrs = dict(headers or client_headers)
        if key is not False:
            hdrs["Idempotency-Key"] = str(key or uuid.uuid4())
        return client.post(
            "/api/payments", json={"policy_id": policy_id, "payment_token": token, **extra}, headers=hdrs
        )

    return _pay
