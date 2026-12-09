# backend/api/routes/customers.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional

from backend.db.database import get_db
from backend.models import Customer, Order
from backend.models.user import User
from backend.core.auth import get_current_tenant_id, require_tenant_staff

router = APIRouter(prefix="/customers", tags=["Customer CRM"])


@router.get("")
def list_customers(
    tenant_id: str = Depends(get_current_tenant_id),
    _: User = Depends(require_tenant_staff),
    limit: Optional[int] = 300,
    db: Session = Depends(get_db),
):
    query = db.query(Customer).filter_by(tenant_id=tenant_id)
    query = query.order_by(Customer.total_spent.desc())
    if limit:
        query = query.limit(limit)
    customers = query.all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "phone": c.phone,
            "email": c.email,
            "governorate": c.governorate,
            "city": c.city,
            "address": c.address,
            "totalOrders": c.total_orders,
            "totalSpent": c.total_spent,
        }
        for c in customers
    ]


@router.get("/{customer_id}")
def get_customer(
    customer_id: str,
    tenant_id: str = Depends(get_current_tenant_id),
    _: User = Depends(require_tenant_staff),
    db: Session = Depends(get_db),
):
    cust = db.query(Customer).filter_by(id=customer_id, tenant_id=tenant_id).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")
    tenant_orders = db.query(Order).filter_by(tenant_id=tenant_id).order_by(Order.created_at.desc()).all()
    orders = [
        o for o in tenant_orders
        if cust.phone and isinstance(o.shipping_address, dict) and o.shipping_address.get("phone") == cust.phone
    ]
    return {
        "id": cust.id,
        "name": cust.name,
        "phone": cust.phone,
        "email": cust.email,
        "governorate": cust.governorate,
        "city": cust.city,
        "address": cust.address,
        "totalOrders": cust.total_orders,
        "totalSpent": cust.total_spent,
        "orders": [
            {"id": o.id, "total": o.total, "status": o.status, "createdAt": o.created_at.isoformat() if o.created_at else None}
            for o in orders
        ],
    }
