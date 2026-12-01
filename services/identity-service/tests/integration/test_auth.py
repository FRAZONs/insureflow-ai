from __future__ import annotations

from insureflow_common.testing import auth_header, make_token

from .conftest import PASSWORD


def test_register_creates_client(register):
    """FR-ID-01/07: self-registration always yields a CLIENT."""
    resp = register()
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["role"] == "CLIENT" and body["email"] == "asha@example.com"
    assert "password" not in body and "password_hash" not in body


def test_register_rejects_role_escalation_field(client):
    """FR-ID-07: unknown fields (e.g. role) are rejected, not ignored."""
    resp = client.post(
        "/api/auth/register",
        json={"email": "x@example.com", "password": PASSWORD, "full_name": "X Y", "role": "ADMIN"},
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_register_duplicate_email_is_409_case_insensitive(register):
    """FR-ID-01: email unique, case-insensitive."""
    register()
    resp = register(email="ASHA@Example.com")
    assert resp.status_code == 409
    assert resp.get_json()["error"]["code"] == "EMAIL_TAKEN"


def test_register_weak_password_is_400(register):
    """FR-ID-02."""
    resp = register(password="password123")
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "WEAK_PASSWORD"


def test_register_invalid_email_is_400(register):
    resp = register(email="not-an-email")
    assert resp.status_code == 400
    assert resp.get_json()["error"]["details"][0]["field"] == "email"


def test_login_returns_access_token_and_httponly_cookie(register, login):
    """FR-ID-03."""
    register()
    resp = login()
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["token_type"] == "Bearer" and body["expires_in"] == 900
    cookie = resp.headers.get("Set-Cookie", "")
    assert "if_refresh=" in cookie and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert "Path=/api/auth" in cookie


def test_login_wrong_password_is_401_generic(register, login):
    """FR-ID-09: no hint whether the email exists."""
    register()
    wrong = login(password="Wrong-Password-1")
    unknown = login(email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.get_json()["error"]["code"] == unknown.get_json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_account_locks_after_five_failures(register, login):
    """FR-ID-09: 5 failures lock the account, even the correct password is refused."""
    register()
    for _ in range(5):
        assert login(password="Wrong-Password-1").status_code == 401
    resp = login()
    assert resp.status_code == 423
    assert resp.get_json()["error"]["code"] == "ACCOUNT_LOCKED"


def test_me_requires_token(client):
    """FR-ID-06 / 401 handling."""
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401
    assert resp.get_json()["error"]["code"] == "UNAUTHORIZED"
    assert resp.get_json()["error"]["request_id"]


def test_me_returns_current_user(register, login, client):
    """FR-ID-06."""
    register()
    token = login().get_json()["access_token"]
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.get_json()["email"] == "asha@example.com"


def test_expired_token_is_401_token_expired(client):
    token = make_token("00000000-0000-0000-0000-000000000001", "CLIENT", ttl=-120)
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.get_json()["error"]["code"] == "TOKEN_EXPIRED"


def test_tampered_token_is_rejected(register, login, client):
    register()
    token = login().get_json()["access_token"]
    header, payload, signature = token.split(".")
    tampered = f"{header}.{payload}.{signature[:-4]}AAAA"
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"})
    assert resp.status_code == 401


def test_refresh_token_type_cannot_be_used_as_access(client):
    token = make_token("00000000-0000-0000-0000-000000000001", "CLIENT", typ="refresh")
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_service_token_rejected_on_user_routes(client):
    """ADR-09: SERVICE tokens cannot call human endpoints."""
    resp = client.get("/api/auth/me", headers=auth_header("policy-service", "SERVICE"))
    assert resp.status_code == 403


def test_refresh_rotates_and_reuse_revokes_family(app, register, login):
    """FR-ID-03/04: rotation, and reuse detection revokes the whole family."""
    register()
    first = app.test_client()
    first.post("/api/auth/login", json={"email": "asha@example.com", "password": PASSWORD})
    old_cookie = first.get_cookie("if_refresh", path="/api/auth").value

    rotated = first.post("/api/auth/refresh")
    assert rotated.status_code == 200
    new_cookie = first.get_cookie("if_refresh", path="/api/auth").value
    assert new_cookie != old_cookie

    attacker = app.test_client()
    attacker.set_cookie("if_refresh", old_cookie, path="/api/auth")
    reuse = attacker.post("/api/auth/refresh")
    assert reuse.status_code == 401
    assert reuse.get_json()["error"]["code"] == "TOKEN_REUSE_DETECTED"

    # The legitimate, newer token is now revoked too.
    assert first.post("/api/auth/refresh").status_code == 401


def test_refresh_without_cookie_is_401(client):
    resp = client.post("/api/auth/refresh")
    assert resp.status_code == 401


def test_logout_revokes_refresh(app, register):
    """FR-ID-05."""
    register()
    c = app.test_client()
    token = c.post("/api/auth/login", json={"email": "asha@example.com", "password": PASSWORD}).get_json()[
        "access_token"
    ]
    resp = c.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 204
    assert c.post("/api/auth/refresh").status_code == 401


def test_change_password(app, register, client, login):
    register()
    token = login().get_json()["access_token"]
    resp = client.put(
        "/api/auth/me/password",
        json={"current_password": PASSWORD, "new_password": "An0ther-Strong-Pass"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 204
    assert login().status_code == 401
    assert login(password="An0ther-Strong-Pass").status_code == 200


def test_jwks_exposes_public_key(client):
    """FR-ID-10."""
    resp = client.get("/api/auth/.well-known/jwks.json")
    assert resp.status_code == 200
    key = resp.get_json()["keys"][0]
    assert key["kty"] == "RSA" and key["alg"] == "RS256" and key["kid"]
    assert "d" not in key  # never the private exponent


def test_request_id_is_propagated(client):
    resp = client.get("/health/live", headers={"X-Request-ID": "abc-123"})
    assert resp.headers["X-Request-ID"] == "abc-123"
