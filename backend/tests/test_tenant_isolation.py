# backend/tests/test_tenant_isolation.py
"""Multi-tenant isolation integration test suite with JWT authentication."""
import uuid
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.db.database import SessionLocal
from backend.models import Tenant, AgentSession, AgentMessage, Product, Order, User, StoreSettings, ThemeConfig


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def sample_tenants(client):
    reg_a = client.post("/api/v1/auth/register", json={
        "email": f"alpha_{uuid.uuid4().hex[:6]}@test.eg",
        "password": "Password@123",
        "full_name": "Alpha Owner",
        "store_name": "متجر ألفا",
    }).json()
    reg_b = client.post("/api/v1/auth/register", json={
        "email": f"beta_{uuid.uuid4().hex[:6]}@test.eg",
        "password": "Password@123",
        "full_name": "Beta Owner",
        "store_name": "متجر بيتا",
    }).json()

    tenant_a_id = reg_a["user"]["tenant_id"]
    tenant_b_id = reg_b["user"]["tenant_id"]

    yield {
        "tenant_a": tenant_a_id,
        "tenant_b": tenant_b_id,
        "headers_a": {"Authorization": f"Bearer {reg_a['access_token']}"},
        "headers_b": {"Authorization": f"Bearer {reg_b['access_token']}"},
    }

    db = SessionLocal()
    try:
        db.query(AgentMessage).filter(AgentMessage.session_id.like("sess_%")).delete(synchronize_session=False)
        db.query(AgentSession).filter(AgentSession.tenant_id.in_([tenant_a_id, tenant_b_id])).delete(synchronize_session=False)
        db.query(Product).filter(Product.tenant_id.in_([tenant_a_id, tenant_b_id])).delete(synchronize_session=False)
        db.query(Order).filter(Order.tenant_id.in_([tenant_a_id, tenant_b_id])).delete(synchronize_session=False)
        db.query(User).filter(User.tenant_id.in_([tenant_a_id, tenant_b_id])).delete(synchronize_session=False)
        db.query(StoreSettings).filter(StoreSettings.tenant_id.in_([tenant_a_id, tenant_b_id])).delete(synchronize_session=False)
        db.query(ThemeConfig).filter(ThemeConfig.tenant_id.in_([tenant_a_id, tenant_b_id])).delete(synchronize_session=False)
        db.query(Tenant).filter(Tenant.id.in_([tenant_a_id, tenant_b_id])).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_agent_sessions_isolation(client, sample_tenants):
    headers_a = sample_tenants["headers_a"]
    headers_b = sample_tenants["headers_b"]
    tid_a = sample_tenants["tenant_a"]

    resp_create = client.post("/api/v1/agent/sessions", json={"title": "جلسة سرية لمتجر ألفا"}, headers=headers_a)
    assert resp_create.status_code == 200
    sess_a_id = resp_create.json()["id"]

    # Store B lists sessions (even trying to spoof ?tenant_id=tid_a) - must NOT see Store A's session
    resp_list_b = client.get(f"/api/v1/agent/sessions?tenant_id={tid_a}", headers=headers_b)
    assert resp_list_b.status_code == 200
    assert not any(s["id"] == sess_a_id for s in resp_list_b.json())

    # Store A lists sessions - MUST contain Store A's session
    resp_list_a = client.get("/api/v1/agent/sessions", headers=headers_a)
    assert resp_list_a.status_code == 200
    assert any(s["id"] == sess_a_id for s in resp_list_a.json())

    # Store B attempts to fetch Store A's session history directly
    resp_detail_cross = client.get(f"/api/v1/agent/sessions/{sess_a_id}", headers=headers_b)
    assert resp_detail_cross.status_code == 200
    assert resp_detail_cross.json()["messages"] == []


def test_products_tenant_isolation(client, sample_tenants):
    tid_a = sample_tenants["tenant_a"]
    tid_b = sample_tenants["tenant_b"]
    prod_id = f"prod_test_{uuid.uuid4().hex[:8]}"

    db = SessionLocal()
    prod_a = Product(
        id=prod_id,
        tenant_id=tid_a,
        name_ar="منتج حصري لمتجر ألفا",
        slug=f"slug-prod-{uuid.uuid4().hex[:4]}",
        price=500.0,
        sku=f"SKU-A-{uuid.uuid4().hex[:4]}",
        stock_qty=10,
        is_active=True,
    )
    db.add(prod_a)
    db.commit()
    db.close()

    resp_b = client.get(f"/api/v1/products?tenant_id={tid_b}")
    assert resp_b.status_code == 200
    assert not any(p["id"] == prod_id for p in resp_b.json())

    resp_a = client.get(f"/api/v1/products?tenant_id={tid_a}")
    assert resp_a.status_code == 200
    assert any(p["id"] == prod_id for p in resp_a.json())


def test_analytics_isolation(client, sample_tenants):
    headers_b = sample_tenants["headers_b"]
    tid_a = sample_tenants["tenant_a"]
    resp = client.get(f"/api/v1/analytics/summary?tenant_id={tid_a}", headers=headers_b)
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("totalOrders", 0) == 0
    assert data.get("totalRevenue", 0) == 0
