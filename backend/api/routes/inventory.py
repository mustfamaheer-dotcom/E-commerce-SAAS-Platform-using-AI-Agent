# backend/api/routes/inventory.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel

from backend.db.database import get_db
from backend.models import Product
from backend.models.user import User
from backend.core.auth import get_current_tenant_id, require_tenant_staff

router = APIRouter(prefix="/inventory", tags=["Inventory Management"])


class StockAdjustPayload(BaseModel):
    stock_qty: int
    low_stock_threshold: int = 5


from typing import Optional

@router.get("")
def get_inventory(
    tenant_id: str = Depends(get_current_tenant_id),
    _: User = Depends(require_tenant_staff),
    limit: Optional[int] = 300,
    db: Session = Depends(get_db),
):
    query = db.query(Product).filter_by(tenant_id=tenant_id)
    query = query.order_by(Product.stock_qty.asc())
    if limit:
        query = query.limit(limit)
    products = query.all()
    return [
        {
            "id": p.id,
            "sku": p.sku,
            "name": p.name_ar,
            "stock": p.stock_qty,
            "threshold": p.low_stock_threshold,
            "price": p.price,
            "costPrice": p.cost_price,
            "isLowStock": p.stock_qty <= p.low_stock_threshold,
        }
        for p in products
    ]


@router.put("/{product_id}")
def update_stock(
    product_id: str,
    payload: StockAdjustPayload,
    tenant_id: str = Depends(get_current_tenant_id),
    _: User = Depends(require_tenant_staff),
    db: Session = Depends(get_db),
):
    prod = db.query(Product).filter_by(id=product_id, tenant_id=tenant_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")

    prod.stock_qty = payload.stock_qty
    prod.low_stock_threshold = payload.low_stock_threshold
    db.commit()

    return {
        "status": "success",
        "message": f"تم تحديث مخزون '{prod.name_ar}' ليصبح {prod.stock_qty} قطعة.",
    }
