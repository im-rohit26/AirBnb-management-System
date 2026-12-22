from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models.auth import User
from app.models.booking import Booking
from app.models.invoice import Invoice
from app.models.property import Guest
from app.services.audit_service import record_audit

router = APIRouter(prefix="/guests", tags=["Guests"])


class GuestCreateUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: Optional[str] = None
    phone: str = Field(min_length=3, max_length=60)
    country: Optional[str] = None
    nationality: Optional[str] = None
    id_type: Optional[str] = None
    id_number: Optional[str] = None
    address: Optional[str] = None
    notes: Optional[str] = None


def _serialize_guest(g: Guest, stats: dict | None = None) -> dict:
    data = {
        "id": g.id,
        "full_name": g.full_name,
        "email": g.email,
        "phone": g.phone,
        "country": g.country,
        "nationality": g.nationality,
        "id_type": g.id_type,
        "id_number": g.id_number,
        "address": g.address,
        "notes": g.notes,
        "created_at": g.created_at.isoformat() if g.created_at else None,
    }
    if stats is not None:
        data.update(stats)
    return data


@router.get("")
def list_guests(
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission("guests", "view")),
    db: Session = Depends(get_db),
):
    q = db.query(Guest).filter(Guest.deleted_at.is_(None))
    if search:
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                Guest.full_name.ilike(term),
                Guest.phone.ilike(term),
                Guest.email.ilike(term),
            )
        )
    total = q.count()
    guests = q.order_by(Guest.created_at.desc()).offset(offset).limit(limit).all()

    items = []
    for g in guests:
        agg = (
            db.query(
                func.count(Booking.id),
                func.coalesce(func.sum(Booking.total_amount), 0),
                func.coalesce(func.sum(Booking.amount_received), 0),
            )
            .filter(Booking.guest_id == g.id, Booking.deleted_at.is_(None), Booking.status != "cancelled")
            .first()
        )
        items.append(
            _serialize_guest(
                g,
                {
                    "total_bookings": int(agg[0] or 0),
                    "total_spent": str(Decimal(str(agg[1] or 0)).quantize(Decimal("0.01"))),
                    "total_paid": str(Decimal(str(agg[2] or 0)).quantize(Decimal("0.01"))),
                },
            )
        )
    return {"items": items, "total": total}


@router.post("", status_code=201)
def create_guest(
    payload: GuestCreateUpdate,
    allow_duplicate: bool = False,
    current_user: User = Depends(require_permission("guests", "create")),
    db: Session = Depends(get_db),
):
    phone_clean = payload.phone.strip()
    email_clean = payload.email.strip().lower() if payload.email else None

    if not allow_duplicate:
        dup_q = db.query(Guest).filter(Guest.deleted_at.is_(None))
        conds = [Guest.phone == phone_clean]
        if email_clean:
            conds.append(func.lower(Guest.email) == email_clean)
        existing = dup_q.filter(or_(*conds)).first()
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"A guest profile already exists ({existing.full_name}, {existing.phone}). Select the existing profile to avoid duplicates.",
            )

    guest = Guest(
        full_name=payload.full_name.strip(),
        email=email_clean,
        phone=phone_clean,
        country=payload.country,
        nationality=payload.nationality,
        id_type=payload.id_type,
        id_number=payload.id_number,
        address=payload.address,
        notes=payload.notes,
    )
    db.add(guest)
    record_audit(db, current_user.id, "CREATE_GUEST", "guest", guest.id, new_values={"full_name": guest.full_name})
    db.commit()
    db.refresh(guest)
    return _serialize_guest(guest, {"total_bookings": 0, "total_spent": "0.00", "total_paid": "0.00"})


@router.get("/{guest_id}")
def get_guest_detail(
    guest_id: str,
    current_user: User = Depends(require_permission("guests", "view")),
    db: Session = Depends(get_db),
):
    guest = db.query(Guest).filter(Guest.id == guest_id, Guest.deleted_at.is_(None)).first()
    if not guest:
        raise HTTPException(status_code=404, detail="Guest not found.")

    bookings = (
        db.query(Booking)
        .filter(Booking.guest_id == guest_id, Booking.deleted_at.is_(None))
        .order_by(Booking.check_in_date.desc())
        .all()
    )
    invoices = (
        db.query(Invoice)
        .filter(Invoice.guest_id == guest_id)
        .order_by(Invoice.issue_date.desc())
        .all()
    )

    today = date.today()
    active_bookings = [b for b in bookings if b.status not in {"cancelled", "no_show"}]
    total_spent = sum((Decimal(str(b.total_amount)) for b in active_bookings), Decimal("0.00"))
    total_paid = sum((Decimal(str(b.amount_received)) for b in active_bookings), Decimal("0.00"))
    upcoming = [b for b in active_bookings if b.check_in_date >= today]
    previous = [b for b in active_bookings if b.check_in_date < today]

    return {
        "guest": _serialize_guest(
            guest,
            {
                "total_bookings": len(active_bookings),
                "total_spent": str(total_spent.quantize(Decimal("0.01"))),
                "total_paid": str(total_paid.quantize(Decimal("0.01"))),
            },
        ),
        "bookings": [
            {
                "id": b.id,
                "booking_reference": b.booking_reference,
                "booking_source": b.booking_source,
                "check_in_date": b.check_in_date.isoformat(),
                "check_out_date": b.check_out_date.isoformat(),
                "nights": b.nights,
                "status": b.status,
                "total_amount": str(b.total_amount),
                "amount_received": str(b.amount_received),
                "outstanding_amount": str(b.outstanding_amount),
                "payment_status": b.payment_status,
            }
            for b in bookings
        ],
        "upcoming_stays_count": len(upcoming),
        "previous_stays_count": len(previous),
        "invoices": [
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "issue_date": inv.issue_date.isoformat(),
                "total_amount": str(inv.total_amount),
                "status": inv.status,
                "payment_status": inv.payment_status,
            }
            for inv in invoices
        ],
    }


@router.patch("/{guest_id}")
def update_guest(
    guest_id: str,
    payload: GuestCreateUpdate,
    current_user: User = Depends(require_permission("guests", "edit")),
    db: Session = Depends(get_db),
):
    guest = db.query(Guest).filter(Guest.id == guest_id, Guest.deleted_at.is_(None)).first()
    if not guest:
        raise HTTPException(status_code=404, detail="Guest not found.")

    guest.full_name = payload.full_name.strip()
    guest.email = payload.email.strip().lower() if payload.email else None
    guest.phone = payload.phone.strip()
    guest.country = payload.country
    guest.nationality = payload.nationality
    guest.id_type = payload.id_type
    guest.id_number = payload.id_number
    guest.address = payload.address
    guest.notes = payload.notes

    record_audit(db, current_user.id, "UPDATE_GUEST", "guest", guest.id, new_values={"full_name": guest.full_name})
    db.commit()
    db.refresh(guest)
    return _serialize_guest(guest)


@router.delete("/{guest_id}")
def delete_guest(
    guest_id: str,
    current_user: User = Depends(require_permission("guests", "delete")),
    db: Session = Depends(get_db),
):
    guest = db.query(Guest).filter(Guest.id == guest_id, Guest.deleted_at.is_(None)).first()
    if not guest:
        raise HTTPException(status_code=404, detail="Guest not found.")
    has_active_booking = (
        db.query(Booking.id)
        .filter(
            Booking.guest_id == guest_id,
            Booking.deleted_at.is_(None),
            Booking.status.in_(["inquiry", "confirmed", "checked_in"]),
        )
        .first()
    )
    if has_active_booking:
        raise HTTPException(
            status_code=400,
            detail="Cannot archive guest with active or upcoming bookings. Cancel or complete them first.",
        )
    guest.deleted_at = datetime.now(timezone.utc)
    record_audit(db, current_user.id, "DELETE_GUEST", "guest", guest.id)
    db.commit()
    return {"message": "Guest profile archived."}
