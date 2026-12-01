from __future__ import annotations

import uuid

from insureflow_common.auth import undeclared_routes

from .conftest import admin_headers, client_headers, service_headers

NEW_PRODUCT = {
    "code": "HEALTH_PLATINUM",
    "name": "Health Platinum",
    "line": "HEALTH",
    "description": "Top-tier cover.",
    "min_sum_insured": {"amount": 100_000_000, "currency": "INR"},
    "max_sum_insured": {"amount": 1_000_000_000, "currency": "INR"},
    "term_options_years": [1, 2],
    "min_entry_age": 18,
    "max_entry_age": 65,
    "features": ["Global cover"],
    "exclusions": ["Cosmetic treatment"],
}


def test_every_route_declares_access(app):
    """skill.md §10: deny by default; no undeclared routes."""
    assert undeclared_routes(app) == []


def test_seeded_catalogue_has_two_products_per_line(client):
    """FR-POL-01: catalogue exists right after migrations, covering all four lines."""
    body = client.get("/api/products?per_page=100").get_json()
    assert body["total"] >= 8
    lines = [p["line"] for p in body["items"]]
    for line in ("LIFE", "HEALTH", "MOTOR", "TRAVEL"):
        assert lines.count(line) >= 2
    silver = next(p for p in body["items"] if p["code"] == "HEALTH_SILVER")
    assert silver["min_sum_insured"] == {"amount": 30_000_000, "currency": "INR"}
    assert silver["term_options_years"] == [1, 2, 3]
    assert silver["features"] and silver["exclusions"] and silver["is_active"] is True


def test_filter_products_by_line(client):
    """FR-POL-01."""
    body = client.get("/api/products?line=MOTOR").get_json()
    assert body["items"] and all(p["line"] == "MOTOR" for p in body["items"])


def test_filter_rejects_unknown_line(client):
    assert client.get("/api/products?line=PET").status_code == 400


def test_get_product_by_id_and_code(client):
    by_code = client.get("/api/products/LIFE_TERM_PLUS")
    assert by_code.status_code == 200
    product_id = by_code.get_json()["id"]
    by_id = client.get(f"/api/products/{product_id}")
    assert by_id.status_code == 200 and by_id.get_json()["code"] == "LIFE_TERM_PLUS"


def test_unknown_product_is_404(client):
    resp = client.get(f"/api/products/{uuid.uuid4()}")
    assert resp.status_code == 404 and resp.get_json()["error"]["code"] == "PRODUCT_NOT_FOUND"


def test_admin_creates_product(client):
    """FR-POL-02: ADMIN can create products."""
    resp = client.post("/api/products", json=NEW_PRODUCT, headers=admin_headers())
    assert resp.status_code == 201
    assert resp.headers["Location"].endswith(resp.get_json()["id"])
    assert client.get("/api/products/HEALTH_PLATINUM").status_code == 200


def test_duplicate_product_code_is_409(client):
    resp = client.post("/api/products", json={**NEW_PRODUCT, "code": "HEALTH_SILVER"}, headers=admin_headers())
    assert resp.status_code == 409 and resp.get_json()["error"]["code"] == "PRODUCT_CODE_EXISTS"


def test_product_validation_errors(client):
    bad = {**NEW_PRODUCT, "max_sum_insured": {"amount": 1, "currency": "INR"}}
    resp = client.post("/api/products", json=bad, headers=admin_headers())
    assert resp.status_code == 400 and resp.get_json()["error"]["code"] == "VALIDATION_ERROR"
    resp = client.post("/api/products", json={**NEW_PRODUCT, "unknown": 1}, headers=admin_headers())
    assert resp.status_code == 400
    resp = client.post(
        "/api/products", json={**NEW_PRODUCT, "min_entry_age": 70, "max_entry_age": 20}, headers=admin_headers()
    )
    assert resp.status_code == 400
    resp = client.post("/api/products", json={**NEW_PRODUCT, "term_options_years": [1, 1]}, headers=admin_headers())
    assert resp.status_code == 400


def test_product_write_requires_admin(client):
    """FR-POL-02: RBAC."""
    assert client.post("/api/products", json=NEW_PRODUCT).status_code == 401
    assert client.post("/api/products", json=NEW_PRODUCT, headers=client_headers()).status_code == 403
    resp = client.patch("/api/products/HEALTH_GOLD", json={"is_active": False}, headers=client_headers())
    assert resp.status_code == 403


def test_admin_replaces_product(client):
    """FR-POL-02: update."""
    body = {k: v for k, v in NEW_PRODUCT.items() if k != "code"}
    resp = client.put("/api/products/HEALTH_GOLD", json=body, headers=admin_headers())
    assert resp.status_code == 200
    assert resp.get_json()["name"] == "Health Platinum" and resp.get_json()["code"] == "HEALTH_GOLD"


def test_admin_deactivates_product(client):
    """FR-POL-02: deactivate (soft) instead of delete."""
    resp = client.patch("/api/products/HEALTH_GOLD", json={"is_active": False}, headers=admin_headers())
    assert resp.status_code == 200 and resp.get_json()["is_active"] is False
    active = client.get("/api/products?line=HEALTH&active=true").get_json()["items"]
    assert "HEALTH_GOLD" not in [p["code"] for p in active]
    audit = client.get("/api/admin/policies/audit?action=PRODUCT_DEACTIVATED", headers=admin_headers()).get_json()
    assert audit["total"] == 1


def test_patch_cannot_invert_bounds(client):
    resp = client.patch(
        "/api/products/HEALTH_SILVER",
        json={"max_sum_insured": {"amount": 1, "currency": "INR"}},
        headers=admin_headers(),
    )
    assert resp.status_code == 422 and resp.get_json()["error"]["code"] == "INVALID_PRODUCT_BOUNDS"
    assert client.get("/api/products/HEALTH_SILVER").get_json()["max_sum_insured"]["amount"] > 1


def test_patch_unknown_product_is_404(client):
    resp = client.patch("/api/products/NOPE_PRODUCT", json={"is_active": False}, headers=admin_headers())
    assert resp.status_code == 404


def test_internal_product_by_code(client):
    """CONTRACTS §3: GET /internal/products/{code} with a SERVICE token."""
    resp = client.get("/internal/products/MOTOR_TWO_WHEELER", headers=service_headers())
    assert resp.status_code == 200 and resp.get_json()["line"] == "MOTOR"
    assert client.get("/internal/products/NOPE", headers=service_headers()).status_code == 404


def test_internal_rejects_user_tokens(client):
    """skill.md §10.5: user tokens are rejected on /internal/*."""
    assert client.get("/internal/products/HEALTH_SILVER", headers=admin_headers()).status_code == 403
    assert client.get("/internal/products/HEALTH_SILVER").status_code == 401


def test_service_token_rejected_on_public_api(client):
    assert client.post("/api/products", json=NEW_PRODUCT, headers=service_headers()).status_code == 403
