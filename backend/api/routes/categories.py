# backend/api/routes/categories.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional, List
import uuid

from backend.db.database import get_db
from backend.models import Category, Product
from backend.models.user import User
from backend.core.auth import get_current_tenant_id, require_tenant_staff

router = APIRouter(prefix="/categories", tags=["Categories Management"])


class CategoryCreatePayload(BaseModel):
    name_ar: str
    name_en: Optional[str] = None
    slug: Optional[str] = None
    image_url: Optional[str] = None
    product_ids: Optional[List[str]] = None


@router.get("")
def list_categories(tenant_id: Optional[str] = "tenant-moustafa-tech", db: Session = Depends(get_db)):
    effective_tid = tenant_id if (tenant_id and tenant_id != "all") else "tenant-moustafa-tech"
    categories = db.query(Category).filter_by(is_active=True, tenant_id=effective_tid).order_by(Category.name_ar.asc()).all()

    result = []
    for c in categories:
        target_tid = effective_tid
        prods = db.query(Product).filter(
            Product.tenant_id == target_tid,
            (Product.category_id == c.id) | (Product.category_id == c.slug),
            Product.is_active == True
        ).all()
        result.append({
            "id": c.id,
            "name": c.name_ar,
            "nameEn": c.name_en,
            "slug": c.slug,
            "imageUrl": c.image_url,
            "productsCount": len(prods),
            "products": [{"id": p.id, "name": p.name_ar, "sku": p.sku, "price": p.price} for p in prods],
        })
    return result


@router.post("")
def create_category(
    payload: CategoryCreatePayload,
    tenant_id: str = Depends(get_current_tenant_id),
    _: User = Depends(require_tenant_staff),
    db: Session = Depends(get_db),
):
    slug = payload.slug or f"cat-{uuid.uuid4().hex[:6]}"
    cat = Category(
        id=f"cat_{uuid.uuid4().hex[:8]}",
        tenant_id=tenant_id,
        name_ar=payload.name_ar,
        name_en=payload.name_en or payload.name_ar,
        slug=slug,
        image_url=payload.image_url,
        is_active=True,
    )
    db.add(cat)
    db.flush()

    if payload.product_ids and len(payload.product_ids) > 0:
        db.query(Product).filter(
            Product.id.in_(payload.product_ids),
            Product.tenant_id == tenant_id
        ).update({"category_id": cat.id}, synchronize_session=False)

    db.commit()
    db.refresh(cat)
    return {"status": "success", "message": f"تم إنشاء القسم '{cat.name_ar}' بنجاح", "id": cat.id}


@router.delete("/{category_id}")
def delete_category(
    category_id: str,
    tenant_id: str = Depends(get_current_tenant_id),
    _: User = Depends(require_tenant_staff),
    db: Session = Depends(get_db),
):
    cat = db.query(Category).filter_by(id=category_id, tenant_id=tenant_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")
    
    # Detach products from this category
    db.query(Product).filter(
        (Product.category_id == cat.id) | (Product.category_id == cat.slug),
        Product.tenant_id == tenant_id,
    ).update({"category_id": None}, synchronize_session=False)

    db.delete(cat)
    db.commit()
    return {"status": "success", "message": "تم حذف القسم بنجاح"}
