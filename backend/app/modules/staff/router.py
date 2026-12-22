from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models.auth import User
from app.models.staff import Staff, StaffAttendance, StaffPayment
from app.services.audit_service import record_audit
from app.services.financial_service import money

router = APIRouter(prefix="/staff", tags=["Staff"])

VALID_ROLES = {"housekeeper", "cleaner", "maintenance", "security", "receptionist", "other"}
VALID_STATUSES = {"active", "on_leave", "inactive", "terminated"}
VALID_PREFS = {"daily", "weekly", "monthly", "custom"}


class StaffCreateUpdate(BaseModel):
    property_id: str
    full_name: str = Field(min_length=2, max_length=200)
    phone: str = Field(min_length=3, max_length=60)
    email: Optional[str] = None
    address: Optional[str] = None
    job_role: str = "housekeeper"
    joining_date: date
    employment_status: str = "active"
    daily_wage: Decimal = Field(ge=0)
    payment_preference: str = "monthly"
    bank_details: Optional[str] = None
    emergency_contact: Optional[str] = None
    notes: Optional[str] = None


def _serialize_staff(db: Session, s: Staff) -> dict:
    total_days = (
        db.query(func.coalesce(func.sum(StaffAttendance.work_units), 0))
        .filter(StaffAttendance.staff_id == s.id)
        .scalar()
    )
    total_paid = (
        db.query(func.coalesce(func.sum(StaffPayment.amount_paid), 0))
        .filter(StaffPayment.staff_id == s.id)
        .scalar()
    )
    last_pay = (
        db.query(StaffPayment)
        .filter(StaffPayment.staff_id == s.id)
        .order_by(StaffPayment.payment_date.desc(), StaffPayment.created_at.desc())
        .first()
    )
    return {
        "id": s.id,
        "property_id": s.property_id,
        "full_name": s.full_name,
        "phone": s.phone,
        "email": s.email,
        "address": s.address,
        "job_role": s.job_role,
        "joining_date": s.joining_date.isoformat(),
        "employment_status": s.employment_status,
        "daily_wage": str(s.daily_wage),
        "payment_preference": s.payment_preference,
        "bank_details": s.bank_details,
        "emergency_contact": s.emergency_contact,
        "notes": s.notes,
        "total_days_worked": str(Decimal(str(total_days or 0)).quantize(Decimal("0.01"))),
        "total_paid": str(Decimal(str(total_paid or 0)).quantize(Decimal("0.01"))),
        "latest_remaining_balance": str(last_pay.remaining_balance) if last_pay else "0.00",
    }


@router.get("")
def list_staff(
    property_id: Optional[str] = None,
    status: Optional[str] = None,
    current_user: User = Depends(require_permission("staff", "view")),
    db: Session = Depends(get_db),
):
    q = db.query(Staff).filter(Staff.deleted_at.is_(None))
    if property_id:
        q = q.filter(Staff.property_id == property_id)
    if status:
        q = q.filter(Staff.employment_status == status)
    members = q.order_by(Staff.full_name.asc()).all()
    return [_serialize_staff(db, s) for s in members]


@router.post("", status_code=201)
def create_staff(
    payload: StaffCreateUpdate,
    current_user: User = Depends(require_permission("staff", "create")),
    db: Session = Depends(get_db),
):
    if payload.job_role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Invalid job role.")
    if payload.employment_status not in VALID_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid employment status.")
    if payload.payment_preference not in VALID_PREFS:
        raise HTTPException(status_code=400, detail="Invalid payment preference.")

    member = Staff(**payload.model_dump())
    member.daily_wage = money(payload.daily_wage)
    db.add(member)
    record_audit(db, current_user.id, "CREATE_STAFF", "staff", member.id, new_values={"full_name": member.full_name, "daily_wage": member.daily_wage})
    db.commit()
    db.refresh(member)
    return _serialize_staff(db, member)


@router.get("/{staff_id}")
def get_staff(
    staff_id: str,
    current_user: User = Depends(require_permission("staff", "view")),
    db: Session = Depends(get_db),
):
    member = db.query(Staff).filter(Staff.id == staff_id, Staff.deleted_at.is_(None)).first()
    if not member:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    return _serialize_staff(db, member)


@router.patch("/{staff_id}")
def update_staff(
    staff_id: str,
    payload: StaffCreateUpdate,
    current_user: User = Depends(require_permission("staff", "edit")),
    db: Session = Depends(get_db),
):
    member = db.query(Staff).filter(Staff.id == staff_id, Staff.deleted_at.is_(None)).first()
    if not member:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    old_wage = member.daily_wage
    for k, v in payload.model_dump().items():
        setattr(member, k, v)
    member.daily_wage = money(payload.daily_wage)
    record_audit(
        db,
        current_user.id,
        "UPDATE_STAFF",
        "staff",
        member.id,
        old_values={"daily_wage": old_wage},
        new_values={"daily_wage": member.daily_wage, "status": member.employment_status},
    )
    db.commit()
    db.refresh(member)
    return _serialize_staff(db, member)


@router.delete("/{staff_id}")
def delete_staff(
    staff_id: str,
    current_user: User = Depends(require_permission("staff", "delete")),
    db: Session = Depends(get_db),
):
    member = db.query(Staff).filter(Staff.id == staff_id, Staff.deleted_at.is_(None)).first()
    if not member:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    member.deleted_at = datetime.now(timezone.utc)
    member.employment_status = "inactive"
    record_audit(db, current_user.id, "DELETE_STAFF", "staff", member.id)
    db.commit()
    return {"message": "Staff member archived."}
