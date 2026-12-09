# backend/api/routes/orders.py
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.core.auth import get_current_tenant_id, require_tenant_staff
from backend.db.database import get_db
from backend.models import Order, OrderStatusLog, Product
from backend.models.user import User
from backend.schemas.order import (
    OrderCreateDTO,
    OrderItemDTO,
    OrderStatusUpdateDTO,
    ShippingAddressDTO,
)
from backend.services.order_service import OrderService

router = APIRouter(prefix="/orders", tags=["Orders & Fulfillment"])


class OrderCreatePayload(BaseModel):
    items: List[Dict[str, Any]]
    shipping_address: Dict[str, Any]
    payment_method: str = "CARD"
    promo_code: Optional[str] = None
    tenant_id: Optional[str] = None


class OrderStatusUpdatePayload(BaseModel):
    status: str
    note: Optional[str] = None


@router.get("")
def list_orders(
    tenant_id: str = Depends(get_current_tenant_id),
    _: User = Depends(require_tenant_staff),
    status: Optional[str] = None,
    limit: Optional[int] = 300,
    db: Session = Depends(get_db),
):
    q = db.query(Order).filter_by(tenant_id=tenant_id)
    if status and status != "ALL":
        q = q.filter_by(status=status.upper())
    q = q.order_by(Order.created_at.desc())
    if limit:
        q = q.limit(limit)
    orders = q.all()
    return [
        {
            "id": o.id,
            "status": o.status,
            "items": o.items,
            "subtotal": o.subtotal,
            "shippingCost": o.shipping_cost,
            "discount": o.discount,
            "total": o.total,
            "paymentMethod": o.payment_method,
            "paymentStatus": o.payment_status,
            "paymentRef": o.payment_ref,
            "trackingNumber": o.bosta_tracking_number,
            "shippingAddress": o.shipping_address,
            "createdAt": o.created_at.isoformat() if o.created_at else None,
        }
        for o in orders
    ]


@router.post("")
def place_order(
    payload: OrderCreatePayload,
    tenant_id: Optional[str] = Query(None),
    x_tenant_id: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    effective_tid = payload.tenant_id or tenant_id or x_tenant_id or "tenant-moustafa-tech"
    if effective_tid == "all":
        raise HTTPException(status_code=400, detail="Valid single tenant_id is required")
    if not payload.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item")

    resolved_items: List[OrderItemDTO] = []
    for item in payload.items:
        pid = item.get("id") or item.get("productId") or item.get("product_id")
        qty = int(item.get("quantity", 1))
        if not pid or qty <= 0:
            raise HTTPException(status_code=400, detail="Invalid order item or quantity")
        prod = db.query(Product).filter_by(id=pid, tenant_id=effective_tid, is_active=True).first()
        if not prod:
            raise HTTPException(status_code=404, detail=f"Product '{pid}' not found in store")
        authoritative_price = float(prod.price)
        resolved_items.append(
            OrderItemDTO(
                product_id=prod.id,
                name=prod.name_ar,
                price=authoritative_price,
                quantity=qty,
                sku=prod.sku,
                total=round(authoritative_price * qty, 2),
            )
        )

    addr = payload.shipping_address or {}
    shipping_dto = ShippingAddressDTO(
        full_name=addr.get("full_name") or addr.get("name") or "عميل زائر",
        phone=addr.get("phone") or "+20 100 000 0000",
        email=addr.get("email"),
        city=addr.get("city") or "Cairo",
        governorate=addr.get("governorate") or addr.get("city") or "Cairo",
        address=addr.get("address") or "",
        postal_code=addr.get("postal_code"),
        notes=addr.get("notes"),
    )

    dto = OrderCreateDTO(
        items=resolved_items,
        shipping_address=shipping_dto,
        payment_method=payload.payment_method.upper(),
        promo_code=payload.promo_code,
    )
    order = OrderService(db).place_order(tenant_id=effective_tid, dto=dto)

    return {
        "status": "success",
        "orderId": order.id,
        "shippingAwb": order.bosta_tracking_number,
        "paymentRef": order.payment_ref,
        "total": order.total,
        "tenantId": effective_tid,
    }


@router.get("/{order_id}")
def get_order(
    order_id: str,
    tenant_id: str = Depends(get_current_tenant_id),
    _: User = Depends(require_tenant_staff),
    db: Session = Depends(get_db),
):
    order = OrderService(db).get_by_id(tenant_id=tenant_id, order_id=order_id)
    logs = (
        db.query(OrderStatusLog)
        .filter_by(order_id=order.id)
        .order_by(OrderStatusLog.created_at.asc())
        .all()
    )

    return {
        "id": order.id,
        "status": order.status,
        "items": order.items,
        "subtotal": order.subtotal,
        "shippingCost": order.shipping_cost,
        "discount": order.discount,
        "total": order.total,
        "paymentMethod": order.payment_method,
        "paymentStatus": order.payment_status,
        "trackingNumber": order.bosta_tracking_number,
        "shippingAddress": order.shipping_address,
        "createdAt": order.created_at.isoformat() if order.created_at else None,
        "timeline": [
            {
                "id": l.id,
                "status": l.status,
                "note": l.note,
                "createdAt": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ],
    }


@router.put("/{order_id}/status")
def update_order_status(
    order_id: str,
    payload: OrderStatusUpdatePayload,
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(require_tenant_staff),
    db: Session = Depends(get_db),
):
    order = OrderService(db).update_order_status(
        tenant_id=tenant_id,
        order_id=order_id,
        dto=OrderStatusUpdateDTO(status=payload.status, note=payload.note),
        updated_by=current_user.id,
    )
    return {
        "status": "success",
        "message": f"تم تحديث حالة الطلب إلى {order.status}",
        "orderId": order.id,
        "newStatus": order.status,
    }
