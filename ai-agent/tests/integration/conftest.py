from __future__ import annotations

import uuid

import pytest
import responses
from agent import MIGRATIONS_DIR, create_app
from flask_migrate import upgrade

from app.extensions import db
from insureflow_common.testing import auth_header, ensure_database, reset_database, truncate_all
from tests.helpers import GW, PRODUCTS, ScriptedProvider

CLIENT_SUB = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER_SUB = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
ADMIN_SUB = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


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
    runtime = app.extensions["agent_runtime"]
    runtime.executor.breaker.close()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def runtime(app):
    return app.extensions["agent_runtime"]


@pytest.fixture()
def gw():
    """Mocked gateway; any unmocked call fails loudly."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@pytest.fixture()
def products_mock(gw):
    gw.add(responses.GET, f"{GW}/api/products", json=PRODUCTS, status=200)
    return gw


@pytest.fixture()
def hdr():
    return auth_header(CLIENT_SUB, "CLIENT")


@pytest.fixture()
def other_hdr():
    return auth_header(OTHER_SUB, "CLIENT")


@pytest.fixture()
def admin_hdr():
    return auth_header(ADMIN_SUB, "ADMIN")


@pytest.fixture()
def new_conv(client):
    def _new(headers):
        resp = client.post("/api/agent/conversations", headers=headers)
        assert resp.status_code == 201
        return resp.get_json()["id"]

    return _new


@pytest.fixture()
def send(client):
    """POST a message and return (response, parsed SSE events)."""
    from tests.helpers import parse_sse

    def _send(conv_id, headers, text):
        resp = client.post(f"/api/agent/conversations/{conv_id}/messages", json={"content": text}, headers=headers)
        if resp.status_code != 200:
            return resp, []
        return resp, parse_sse(resp.get_data(as_text=True))

    return _send


@pytest.fixture()
def script(runtime):
    """Swap the model for a scripted one for the duration of a test."""
    original = runtime.loop.provider

    def _set(steps):
        provider = ScriptedProvider(steps)
        runtime.loop.provider = provider
        return provider

    yield _set
    runtime.loop.provider = original


def new_uuid() -> str:
    return str(uuid.uuid4())
