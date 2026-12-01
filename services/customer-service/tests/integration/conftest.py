from __future__ import annotations

import io
import uuid

import pytest
from flask_migrate import upgrade

from app import MIGRATIONS_DIR, create_app
from app.extensions import db
from insureflow_common.testing import auth_header, ensure_database, reset_database, truncate_all

PDF_BYTES = b"%PDF-1.4\n% test document\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def profile_payload(**overrides):
    body = {
        "full_name": "Asha Rao",
        "email": "asha@example.com",
        "phone": "+919812345678",
        "date_of_birth": "1990-05-17",
        "gender": "FEMALE",
        "smoker": False,
        "annual_income_band": "10L_25L",
        "occupation": "Engineer",
        "address": {"line1": "12 MG Road", "city": "Bengaluru", "state": "Karnataka", "pincode": "560001"},
    }
    body.update(overrides)
    return body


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
def client_id():
    return str(uuid.uuid4())


@pytest.fixture()
def client_headers(client_id):
    return auth_header(client_id, "CLIENT")


@pytest.fixture()
def admin_headers():
    return auth_header(str(uuid.uuid4()), "ADMIN")


@pytest.fixture()
def create_profile(client):
    def _create(sub=None, **overrides):
        sub = sub or str(uuid.uuid4())
        resp = client.post("/api/customers", json=profile_payload(**overrides), headers=auth_header(sub, "CLIENT"))
        assert resp.status_code == 201, resp.get_json()
        return sub

    return _create


@pytest.fixture()
def upload(client):
    def _upload(customer_id, headers, data=PDF_BYTES, doc_type="PAN", filename="pan.pdf", **form):
        return client.post(
            f"/api/customers/{customer_id}/documents",
            data={"doc_type": doc_type, "file": (io.BytesIO(data), filename), **form},
            headers=headers,
            content_type="multipart/form-data",
        )

    return _upload
