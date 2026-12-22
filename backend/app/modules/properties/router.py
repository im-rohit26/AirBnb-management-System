from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_permission
from app.models.auth import User
from app.models.property import Property, PropertySettings
from app.services.audit_service import record_audit
from app.services.storage_service import storage_service

router = APIRouter(prefix="/properties", tags=["Properties & Settings"])


class PropertyCreateUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    address: str = Field(min_length=3)
    country: str = Field(min_length=2, max_length=100)
    city: str = Field(min_length=2, max_length=100)
    contact_number: str = Field(min_length=3, max_length=50)
    email: EmailStr
    currency: str = Field(default="NAD", max_length=10)
    currency_symbol: str = Field(default="N$", max_length=10)
    tax_id: Optional[str] = None
    registration_no: Optional[str] = "16657091"
    website: Optional[str] = "www.easystaynamibia.com"
    bank_name: Optional[str] = "FNB Namibia"
    bank_account_name: Optional[str] = "EasyStay Homes"
    bank_account_number: Optional[str] = "64291630943"
    default_tax_rate: Decimal = Field(default=Decimal("0.00"), ge=0, le=100)
    timezone: str = "Africa/Windhoek"


class PropertySettingsUpdate(BaseModel):
    invoice_prefix: str = Field(default="INV", min_length=1, max_length=20)
    receipt_prefix: str = Field(default="RCP", min_length=1, max_length=20)
    booking_prefix: str = Field(default="BK", min_length=1, max_length=20)
    default_checkin_time: str = "14:00"
    default_checkout_time: str = "11:00"
    invoice_terms: Optional[str] = None
    invoice_footer_note: Optional[str] = None
    paid_leave_days_per_month: Decimal = Field(default=Decimal("0.00"), ge=0, le=31)
    session_inactivity_days: int = Field(default=7, ge=1, le=90)
    email_notifications_enabled: bool = False


def _serialize_property(p: Property) -> dict:
    logo_url = None
    if p.logo_storage_path:
        try:
            logo_url = storage_service.create_signed_url(p.logo_storage_path, expires_in=3600)
        except Exception:
            logo_url = None
    return {
        "id": p.id,
        "name": p.name,
        "address": p.address,
        "country": p.country,
        "city": p.city,
        "contact_number": p.contact_number,
        "email": p.email,
        "currency": p.currency,
        "currency_symbol": p.currency_symbol,
        "tax_id": p.tax_id,
        "registration_no": p.registration_no,
        "website": p.website,
        "bank_name": p.bank_name,
        "bank_account_name": p.bank_account_name,
        "bank_account_number": p.bank_account_number,
        "default_tax_rate": str(p.default_tax_rate),
        "logo_storage_path": p.logo_storage_path,
        "logo_url": logo_url,
        "timezone": p.timezone,
        "is_active": p.is_active,
        "settings": {
            "invoice_prefix": p.settings.invoice_prefix,
            "receipt_prefix": p.settings.receipt_prefix,
            "booking_prefix": p.settings.booking_prefix,
            "default_checkin_time": p.settings.default_checkin_time,
            "default_checkout_time": p.settings.default_checkout_time,
            "invoice_terms": p.settings.invoice_terms,
            "invoice_footer_note": p.settings.invoice_footer_note,
            "paid_leave_days_per_month": str(p.settings.paid_leave_days_per_month),
            "session_inactivity_days": p.settings.session_inactivity_days,
            "email_notifications_enabled": p.settings.email_notifications_enabled,
        }
        if p.settings
        else None,
    }


@router.get("")
def list_properties(
    current_user: User = Depends(require_permission("properties", "view")),
    db: Session = Depends(get_db),
):
    props = db.query(Property).options(joinedload(Property.settings)).order_by(Property.created_at.asc()).all()
    return [_serialize_property(p) for p in props]


@router.post("", status_code=201)
def create_property(
    payload: PropertyCreateUpdate,
    current_user: User = Depends(require_permission("properties", "create")),
    db: Session = Depends(get_db),
):
    prop = Property(**payload.model_dump())
    db.add(prop)
    db.flush()
    db.add(PropertySettings(property_id=prop.id))
    record_audit(db, current_user.id, "CREATE_PROPERTY", "property", prop.id, new_values={"name": prop.name})
    db.commit()
    db.refresh(prop)
    return _serialize_property(prop)


@router.patch("/{property_id}")
def update_property(
    property_id: str,
    payload: PropertyCreateUpdate,
    current_user: User = Depends(require_permission("properties", "edit")),
    db: Session = Depends(get_db),
):
    prop = db.query(Property).options(joinedload(Property.settings)).filter(Property.id == property_id).first()
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found.")
    for k, v in payload.model_dump().items():
        setattr(prop, k, v)
    record_audit(db, current_user.id, "UPDATE_PROPERTY", "property", prop.id, new_values={"name": prop.name})
    db.commit()
    db.refresh(prop)
    return _serialize_property(prop)


@router.post("/{property_id}/logo")
async def upload_property_logo(
    property_id: str,
    file: UploadFile = File(...),
    current_user: User = Depends(require_permission("properties", "edit")),
    db: Session = Depends(get_db),
):
    prop = db.query(Property).filter(Property.id == property_id).first()
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found.")
    if file.content_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise HTTPException(status_code=400, detail="Only PNG, JPEG, or WebP logos are supported.")

    data = await file.read()
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Logo file must be under 2 MB.")

    ext = "png" if "png" in file.content_type else ("webp" if "webp" in file.content_type else "jpg")
    storage_path = f"logos/{property_id}.{ext}"
    storage_service.upload_bytes(storage_path, data, content_type=file.content_type)
    prop.logo_storage_path = storage_path
    db.commit()
    db.refresh(prop)
    return _serialize_property(prop)


@router.put("/{property_id}/settings")
def update_property_settings(
    property_id: str,
    payload: PropertySettingsUpdate,
    current_user: User = Depends(require_permission("settings", "edit")),
    db: Session = Depends(get_db),
):
    prop = db.query(Property).options(joinedload(Property.settings)).filter(Property.id == property_id).first()
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found.")

    if not prop.settings:
        prop.settings = PropertySettings(property_id=prop.id)
        db.add(prop.settings)

    for k, v in payload.model_dump().items():
        setattr(prop.settings, k, v)
    record_audit(db, current_user.id, "UPDATE_SETTINGS", "property_settings", prop.id)
    db.commit()
    db.refresh(prop)
    return _serialize_property(prop)
