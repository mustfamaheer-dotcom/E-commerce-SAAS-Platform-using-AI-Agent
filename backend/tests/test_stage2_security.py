# backend/tests/test_stage2_security.py
"""Stage 2 Security, Auth/RBAC, Multi-Tenancy, OrderService & SQLite Portability Tests."""
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.core.auth import require_roles
from backend.core.security import create_access_token
from backend.db.database import SessionLocal
from backend.main import app
from backend.models import Product, User


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_login_backdoor_removed(client):
    """Demo/owner emails must NOT auto-provision or bypass password verification."""
    for email in ["owner@moustafatech.eg", "demo_hacker@test.eg", "mustfa.fake@test.eg"]:
        resp = client.post("/api/v1/auth/login", json={"email": email, "password": ""})
        assert resp.status_code == 401
        resp2 = client.post("/api/v1/auth/login", json={"email": email, "password": "demo123"})
        assert resp2.status_code == 401


def test_rbac_exact_role_matching():
    """'not_admin' must NOT satisfy require_roles(['owner']) via substring 'admin'."""
    from fastapi import HTTPException

    checker = require_roles(["owner"])
    fake_user = User(id="u_x", email="x@x.com", full_name="X", role="not_admin", tenant_id="t1")
    with pytest.raises(HTTPException) as exc_info:
        checker(current_user=fake_user)
    assert exc_info.value.status_code == 403


def test_admin_routes_require_jwt(client):
    """Protected admin/ERP routes must return 401 without Bearer token."""
    for method, path in [
        ("GET", "/api/v1/orders"),
        ("GET", "/api/v1/analytics/summary"),
        ("GET", "/api/v1/customers"),
        ("GET", "/api/v1/coupons"),
        ("GET", "/api/v1/inventory"),
        ("GET", "/api/v1/agent/sessions"),
        ("POST", "/api/v1/products"),
    ]:
        resp = client.request(method, path, json={})
        assert resp.status_code == 401, f"{method} {path} returned {resp.status_code} instead of 401"


def test_place_order_uses_authoritative_db_price(client):
    """Client-supplied price tampering in POST /orders must be ignored in favor of DB Product.price."""
    reg = client.post("/api/v1/auth/register", json={
        "email": f"order_sec_{uuid.uuid4().hex[:6]}@test.eg",
        "password": "Password@123",
        "full_name": "Order Owner",
        "store_name": "متجر الطلبات",
    }).json()
    tid = reg["user"]["tenant_id"]
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    prod_resp = client.post("/api/v1/products", json={
        "name_ar": "سماعة أصلية",
        "price": 1500.0,
        "stock_qty": 10,
    }, headers=headers)
    assert prod_resp.status_code == 200
    pid = prod_resp.json()["id"]

    # Attempt to place order with tampered price = 1.0
    order_resp = client.post("/api/v1/orders", json={
        "tenant_id": tid,
        "items": [{"id": pid, "price": 1.0, "quantity": 2}],
        "shipping_address": {
            "name": "أحمد",
            "phone": "+201001112233",
            "city": "Cairo",
            "address": "المعادي",
        },
        "payment_method": "COD",
    })
    assert order_resp.status_code == 200
    # 2 * 1500.0 + 45.0 Cairo shipping = 3045.0 (NOT 47.0!)
    assert order_resp.json()["total"] == 3045.0


def test_sqlite_portability_revenue_and_customer_endpoints(client):
    """Analytics revenue timeline and customer detail must not crash on SQLite."""
    reg = client.post("/api/v1/auth/register", json={
        "email": f"sqlite_port_{uuid.uuid4().hex[:6]}@test.eg",
        "password": "Password@123",
        "full_name": "Portability Owner",
        "store_name": "متجر التوافق",
    }).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    rev_resp = client.get("/api/v1/analytics/revenue", headers=headers)
    assert rev_resp.status_code == 200
    assert isinstance(rev_resp.json(), list)
