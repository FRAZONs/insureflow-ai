from __future__ import annotations

import pytest
from flask_migrate import upgrade

from app import MIGRATIONS_DIR, create_app
from app.extensions import db
from insureflow_common.testing import ensure_database, reset_database, truncate_all

PASSWORD = "Sup3r-Secure-Pass"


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
def register(client):
    def _register(email="asha@example.com", password=PASSWORD, full_name="Asha Rao", phone="+919812345678"):
        return client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "full_name": full_name, "phone": phone},
        )

    return _register


@pytest.fixture()
def login(client):
    def _login(email="asha@example.com", password=PASSWORD):
        return client.post("/api/auth/login", json={"email": email, "password": password})

    return _login


@pytest.fixture()
def admin_token(app, client):
    from app.services import auth_service

    with app.app_context():
        auth_service.create_user("admin@example.com", PASSWORD, "Admin User", None, "ADMIN")
        db.session.commit()
    resp = client.post("/api/auth/login", json={"email": "admin@example.com", "password": PASSWORD})
    return resp.get_json()["access_token"]
