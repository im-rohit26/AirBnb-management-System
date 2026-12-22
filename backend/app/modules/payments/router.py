from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_permission
from app.models.auth import User
from app.models.property import Property
from app.models.staff import Staff, StaffAttendance, StaffPayment, StaffPaymentReceipt
from app.services.audit_service import record_audit
from app.services.financial_service import money
from app.services.pdf_service import generate_staff_receipt_pdf
from app.services.sequence_service import next_sequence_number
from app.services.storage_service import storage_service

router = APIRouter(prefix="/staff-payments", tags=["Staff Payments & Receipts"])


class CreateStaffPaymentRequest(BaseModel):
    staff_id: str
    payment_date: date
    period_start: date
    period_end: date
    advance_deducted: Decimal = Field(default=Decimal("0.00"), ge=0)
    advance_paid: Decimal = Field(default=Decimal("0.00"), ge=0)
    amount_paid: Decimal = Field(ge=0)
    payment_method: str = "cash"
    transaction_reference: Optional[str] = None
    idempotency_key: Optional[str] = None
    notes: Optional[str] = None
    allow_overlapping_period: bool = False


def _serialize_payment(p: StaffPayment) -> dict:
    return {
        "id": p.id,
        "payment_reference": p.payment_reference,
        "staff_id": p.staff_id,
        "staff_name": p.staff.full_name if p.staff else "",
        "job_role": p.staff.job_role if p.staff else "",
        "property_id": p.property_id,
        "payment_date": p.payment_date.isoformat(),
        "period_start": p.period_start.isoformat(),
        "period_end": p.period_end.isoformat(),
        "days_worked": str(p.days_worked),
        "daily_wage_snapshot": str(p.daily_wage_snapshot),
        "gross_salary": str(p.gross_salary),
        "previous_outstanding": str(p.previous_outstanding),
        "advance_deducted": str(p.advance_deducted),
        "advance_paid": str(p.advance_paid),
        "amount_paid": str(p.amount_paid),
        "remaining_balance": str(p.remaining_balance),
        "payment_method": p.payment_method,
        "transaction_reference": p.transaction_reference,
        "notes": p.notes,
        "has_receipt": p.receipt is not None,
        "receipt": {
            "id": p.receipt.id,
            "receipt_number": p.receipt.receipt_number,
            "issue_date": p.receipt.issue_date.isoformat(),
            "generated_at": p.receipt.generated_at.isoformat(),
        }
        if p.receipt
        else None,
    }


def _compute_wage_preview(db: Session, staff: Staff, period_start: date, period_end: date) -> dict:
    if period_end < period_start:
        raise HTTPException(status_code=422, detail="Period end date must be on or after start date.")

    days_worked_raw = (
        db.query(func.coalesce(func.sum(StaffAttendance.work_units), 0))
        .filter(
            StaffAttendance.staff_id == staff.id,
            StaffAttendance.attendance_date >= period_start,
            StaffAttendance.attendance_date <= period_end,
        )
        .scalar()
    )
    days_worked = Decimal(str(days_worked_raw or 0)).quantize(Decimal("0.01"))
    daily_wage = money(staff.daily_wage)
    gross_salary = money(days_worked * daily_wage)

    last_pay = (
        db.query(StaffPayment)
        .filter(StaffPayment.staff_id == staff.id)
        .order_by(StaffPayment.payment_date.desc(), StaffPayment.created_at.desc())
        .first()
    )
    previous_outstanding = money(last_pay.remaining_balance) if last_pay else Decimal("0.00")

    return {
        "staff_id": staff.id,
        "staff_name": staff.full_name,
        "daily_wage": daily_wage,
        "days_worked": days_worked,
        "gross_salary": gross_salary,
        "previous_outstanding": previous_outstanding,
        "total_payable": money(gross_salary + previous_outstanding),
    }


@router.get("/calculate")
def calculate_staff_payable(
    staff_id: str = Query(...),
    period_start: date = Query(...),
    period_end: date = Query(...),
    current_user: User = Depends(require_permission("staff_payments", "view")),
    db: Session = Depends(get_db),
):
    staff = db.query(Staff).filter(Staff.id == staff_id, Staff.deleted_at.is_(None)).first()
    if not staff:
        raise HTTPException(status_code=404, detail="Staff member not found.")
    calc = _compute_wage_preview(db, staff, period_start, period_end)
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in calc.items()}


@router.get("")
def list_staff_payments(
    staff_id: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(require_permission("staff_payments", "view")),
    db: Session = Depends(get_db),
):
    q = db.query(StaffPayment).options(joinedload(StaffPayment.staff), joinedload(StaffPayment.receipt))
    if staff_id:
        q = q.filter(StaffPayment.staff_id == staff_id)
    if date_from:
        q = q.filter(StaffPayment.payment_date >= date_from)
    if date_to:
        q = q.filter(StaffPayment.payment_date <= date_to)
    payments = q.order_by(StaffPayment.payment_date.desc(), StaffPayment.created_at.desc()).all()
    return [_serialize_payment(p) for p in payments]


@router.post("", status_code=201)
def create_staff_payment(
    payload: CreateStaffPaymentRequest,
    current_user: User = Depends(require_permission("staff_payments", "create")),
    db: Session = Depends(get_db),
):
    if payload.idempotency_key:
        existing = (
            db.query(StaffPayment)
            .options(joinedload(StaffPayment.staff), joinedload(StaffPayment.receipt))
            .filter(StaffPayment.idempotency_key == payload.idempotency_key)
            .first()
        )
        if existing:
            return _serialize_payment(existing)

    staff = db.query(Staff).filter(Staff.id == payload.staff_id, Staff.deleted_at.is_(None)).first()
    if not staff:
        raise HTTPException(status_code=404, detail="Staff member not found.")

    # Duplicate / overlapping period guard
    if not payload.allow_overlapping_period:
        overlap = (
            db.query(StaffPayment)
            .filter(
                StaffPayment.staff_id == staff.id,
                StaffPayment.period_start <= payload.period_end,
                StaffPayment.period_end >= payload.period_start,
                StaffPayment.remaining_balance == Decimal("0.00"),
            )
            .first()
        )
        if overlap:
            raise HTTPException(
                status_code=409,
                detail=f"Salary for this period overlaps with an already settled payment ({overlap.payment_reference}).",
            )

    calc = _compute_wage_preview(db, staff, payload.period_start, payload.period_end)
    gross_salary = calc["gross_salary"]
    prev_out = calc["previous_outstanding"]
    adv_deduct = money(payload.advance_deducted)
    adv_paid = money(payload.advance_paid)
    amt_paid = money(payload.amount_paid)

    net_payable = money(gross_salary + prev_out - adv_deduct)
    # Regular wage payment reduces payable; advance_paid is recorded separately
    remaining = max(Decimal("0.00"), money(net_payable - amt_paid))

    pay_ref = next_sequence_number(
        db, "PAY", payload.payment_date.year, model_col=StaffPayment.payment_reference
    )
    payment = StaffPayment(
        payment_reference=pay_ref,
        staff_id=staff.id,
        property_id=staff.property_id,
        payment_date=payload.payment_date,
        period_start=payload.period_start,
        period_end=payload.period_end,
        days_worked=calc["days_worked"],
        daily_wage_snapshot=calc["daily_wage"],
        gross_salary=gross_salary,
        previous_outstanding=prev_out,
        advance_deducted=adv_deduct,
        advance_paid=adv_paid,
        amount_paid=amt_paid,
        remaining_balance=remaining,
        payment_method=payload.payment_method,
        transaction_reference=payload.transaction_reference,
        idempotency_key=payload.idempotency_key,
        notes=payload.notes,
        recorded_by=current_user.id,
    )
    db.add(payment)
    db.flush()
    record_audit(
        db,
        current_user.id,
        "CREATE_STAFF_PAYMENT",
        "staff_payment",
        payment.id,
        new_values={"payment_reference": pay_ref, "amount_paid": amt_paid, "remaining": remaining},
    )
    db.commit()
    db.refresh(payment)
    return _serialize_payment(payment)


@router.post("/{payment_id}/receipt", status_code=201)
def generate_payment_receipt(
    payment_id: str,
    current_user: User = Depends(require_permission("staff_payments", "create")),
    db: Session = Depends(get_db),
):
    """Explicitly generate a Staff Payment Receipt / Wage Statement PDF on user click."""
    payment = (
        db.query(StaffPayment)
        .options(joinedload(StaffPayment.staff), joinedload(StaffPayment.receipt))
        .filter(StaffPayment.id == payment_id)
        .first()
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Staff payment record not found.")

    if payment.receipt:
        return _serialize_payment(payment)

    prop = (
        db.query(Property)
        .options(joinedload(Property.settings))
        .filter(Property.id == payment.property_id)
        .first()
    )
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found.")

    prefix = prop.settings.receipt_prefix if prop.settings else "RCP"
    today = date.today()
    receipt_number = next_sequence_number(
        db, prefix, today.year, model_col=StaffPaymentReceipt.receipt_number
    )

    prop_snapshot = {
        "name": prop.name,
        "address": prop.address,
        "city": prop.city,
        "contact_number": prop.contact_number,
        "email": prop.email,
    }
    staff_snapshot = {
        "full_name": payment.staff.full_name if payment.staff else "",
        "job_role": payment.staff.job_role if payment.staff else "",
        "phone": payment.staff.phone if payment.staff else "",
    }
    payment_snapshot = {
        "payment_reference": payment.payment_reference,
        "payment_date": payment.payment_date.isoformat(),
        "period_start": payment.period_start.isoformat(),
        "period_end": payment.period_end.isoformat(),
        "days_worked": str(payment.days_worked),
        "daily_wage_snapshot": str(payment.daily_wage_snapshot),
        "gross_salary": str(payment.gross_salary),
        "previous_outstanding": str(payment.previous_outstanding),
        "advance_deducted": str(payment.advance_deducted),
        "advance_paid": str(payment.advance_paid),
        "amount_paid": str(payment.amount_paid),
        "remaining_balance": str(payment.remaining_balance),
        "payment_method": payment.payment_method,
        "transaction_reference": payment.transaction_reference,
        "notes": payment.notes,
    }

    logo_bytes = None
    if prop.logo_storage_path:
        try:
            logo_bytes = storage_service.download_bytes(prop.logo_storage_path)
        except Exception:
            logo_bytes = None

    pdf_bytes = generate_staff_receipt_pdf(
        {
            "receipt_number": receipt_number,
            "issue_date": today.isoformat(),
            "currency_symbol": prop.currency_symbol,
            "property_snapshot": prop_snapshot,
            "staff_snapshot": staff_snapshot,
            "payment_snapshot": payment_snapshot,
        },
        logo_bytes=logo_bytes,
    )

    storage_path = f"receipts/{today.year}/{receipt_number}.pdf"
    storage_service.upload_bytes(storage_path, pdf_bytes, content_type="application/pdf")

    receipt = StaffPaymentReceipt(
        receipt_number=receipt_number,
        staff_payment_id=payment.id,
        staff_id=payment.staff_id,
        issue_date=today,
        pdf_storage_path=storage_path,
        snapshot={
            "property": prop_snapshot,
            "staff": staff_snapshot,
            "payment": payment_snapshot,
            "currency_symbol": prop.currency_symbol,
        },
        generated_by=current_user.id,
        generated_at=datetime.now(timezone.utc),
    )
    db.add(receipt)
    record_audit(
        db,
        current_user.id,
        "GENERATE_STAFF_RECEIPT",
        "staff_payment_receipt",
        receipt.id,
        new_values={"receipt_number": receipt_number, "payment_id": payment.id},
    )
    db.commit()
    db.refresh(payment)
    return _serialize_payment(payment)


@router.get("/{payment_id}/receipt/pdf")
def download_receipt_pdf(
    payment_id: str,
    current_user: User = Depends(require_permission("staff_payments", "view")),
    db: Session = Depends(get_db),
):
    receipt = db.query(StaffPaymentReceipt).filter(StaffPaymentReceipt.staff_payment_id == payment_id).first()
    if not receipt or not receipt.pdf_storage_path:
        raise HTTPException(status_code=404, detail="Staff payment receipt not generated yet.")
    try:
        pdf_bytes = storage_service.download_bytes(receipt.pdf_storage_path)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Stored receipt PDF missing.")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{receipt.receipt_number}.pdf"'},
    )


@router.get("/{payment_id}/receipt/download-url")
def get_receipt_signed_url(
    payment_id: str,
    request: Request,
    current_user: User = Depends(require_permission("staff_payments", "view")),
    db: Session = Depends(get_db),
):
    receipt = db.query(StaffPaymentReceipt).filter(StaffPaymentReceipt.staff_payment_id == payment_id).first()
    if not receipt or not receipt.pdf_storage_path:
        raise HTTPException(status_code=404, detail="Receipt not generated yet.")
    base_url = str(request.base_url).rstrip("/")
    signed_url = storage_service.create_signed_url(receipt.pdf_storage_path, expires_in=120, base_api_url=base_url)
    return {"signed_url": signed_url, "receipt_number": receipt.receipt_number}


@router.delete("/{payment_id}")
def delete_staff_payment(
    payment_id: str,
    current_user: User = Depends(require_permission("staff_payments", "delete")),
    db: Session = Depends(get_db),
):
    payment = (
        db.query(StaffPayment)
        .options(joinedload(StaffPayment.receipt))
        .filter(StaffPayment.id == payment_id)
        .first()
    )
    if not payment:
        raise HTTPException(status_code=404, detail="Staff payment record not found.")

    record_audit(
        db,
        current_user.id,
        "DELETE_STAFF_PAYMENT",
        "staff_payment",
        payment.id,
        old_values={
            "payment_reference": payment.payment_reference,
            "staff_id": payment.staff_id,
            "amount_paid": payment.amount_paid,
            "had_receipt": payment.receipt is not None,
        },
    )
    db.delete(payment)
    db.commit()
    return {"message": "Staff payment deleted."}
