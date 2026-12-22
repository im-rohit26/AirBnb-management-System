from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import has_permission, require_permission
from app.models.auth import User
from app.models.booking import Booking, BookingCommission, BookingPayment, BookingRoom
from app.models.invoice import Invoice
from app.models.property import Guest, Property, Room
from app.modules.rooms.router import ACTIVE_BOOKING_STATUSES, get_overlapping_room_ids
from app.services.audit_service import record_audit
from app.services.financial_service import (
    calculate_booking_financials,
    calculate_commission,
    calculate_nights,
    money,
)
from app.services.sequence_service import next_sequence_number

router = APIRouter(prefix="/bookings", tags=["Bookings & Calendar"])

VALID_BOOKING_SOURCES = {
    "airbnb",
    "booking_com",
    "other_ota",
    "direct_phone",
    "whatsapp",
    "walk_in",
    "other",
}
VALID_BOOKING_STATUSES = {"inquiry", "confirmed", "checked_in", "checked_out", "cancelled", "no_show"}


class InlineGuestInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    phone: str = Field(min_length=3, max_length=60)
    email: Optional[str] = None
    country: Optional[str] = None


class BookingCreateRequest(BaseModel):
    property_id: str
    guest_id: Optional[str] = None
    new_guest: Optional[InlineGuestInput] = None
    booking_source: str = "airbnb"
    external_reference: Optional[str] = None
    check_in_date: date
    check_in_time: str = "14:00"
    check_out_date: date
    check_out_time: str = "11:00"
    adults: int = Field(default=1, ge=1, le=30)
    children: int = Field(default=0, ge=0, le=30)
    room_ids: List[str] = Field(min_length=1)
    status: str = "confirmed"
    price_per_night: Decimal = Field(ge=0)
    additional_charges: Decimal = Field(default=Decimal("0.00"), ge=0)
    extra_guest_charges: Decimal = Field(default=Decimal("0.00"), ge=0)
    cleaning_charges: Decimal = Field(default=Decimal("0.00"), ge=0)
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    tax_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    amount_received: Decimal = Field(default=Decimal("0.00"), ge=0)
    payment_method: Optional[str] = None
    notes: Optional[str] = None

    # Platform Commission
    is_commission_applicable: Optional[bool] = None
    platform_name: Optional[str] = None
    commission_type: str = "percentage"
    commission_rate: Decimal = Field(default=Decimal("0.00"), ge=0)
    manual_commission_amount: Optional[Decimal] = Field(default=None, ge=0)


class BookingUpdateRequest(BaseModel):
    booking_source: Optional[str] = None
    external_reference: Optional[str] = None
    check_in_date: Optional[date] = None
    check_in_time: Optional[str] = None
    check_out_date: Optional[date] = None
    check_out_time: Optional[str] = None
    adults: Optional[int] = Field(default=None, ge=1)
    children: Optional[int] = Field(default=None, ge=0)
    room_ids: Optional[List[str]] = None
    status: Optional[str] = None
    price_per_night: Optional[Decimal] = Field(default=None, ge=0)
    additional_charges: Optional[Decimal] = Field(default=None, ge=0)
    extra_guest_charges: Optional[Decimal] = Field(default=None, ge=0)
    cleaning_charges: Optional[Decimal] = Field(default=None, ge=0)
    discount_amount: Optional[Decimal] = Field(default=None, ge=0)
    tax_amount: Optional[Decimal] = Field(default=None, ge=0)
    payment_method: Optional[str] = None
    notes: Optional[str] = None
    is_commission_applicable: Optional[bool] = None
    platform_name: Optional[str] = None
    commission_type: Optional[str] = None
    commission_rate: Optional[Decimal] = Field(default=None, ge=0)
    manual_commission_amount: Optional[Decimal] = Field(default=None, ge=0)


class AddBookingPaymentRequest(BaseModel):
    amount: Decimal = Field(gt=0)
    payment_date: date
    payment_method: str
    reference_number: Optional[str] = None
    notes: Optional[str] = None


class CancelBookingRequest(BaseModel):
    reason: Optional[str] = None


def _serialize_booking(b: Booking, include_financials: bool = True, invoices_list: list | None = None) -> dict:
    rooms_info = [
        {
            "id": br.room_id,
            "room_number": br.room.room_number if br.room else "",
            "room_name": br.room.room_name if br.room else "",
            "room_type": br.room.room_type if br.room else "",
            "nightly_rate": str(br.nightly_rate),
        }
        for br in (b.rooms or [])
    ]
    data = {
        "id": b.id,
        "booking_reference": b.booking_reference,
        "property_id": b.property_id,
        "guest_id": b.guest_id,
        "guest": {
            "id": b.guest.id,
            "full_name": b.guest.full_name,
            "email": b.guest.email,
            "phone": b.guest.phone,
            "address": b.guest.address,
        }
        if b.guest
        else None,
        "booking_source": b.booking_source,
        "external_reference": b.external_reference,
        "check_in_date": b.check_in_date.isoformat(),
        "check_in_time": b.check_in_time,
        "check_out_date": b.check_out_date.isoformat(),
        "check_out_time": b.check_out_time,
        "nights": b.nights,
        "adults": b.adults,
        "children": b.children,
        "num_rooms": b.num_rooms,
        "rooms": rooms_info,
        "status": b.status,
        "payment_status": b.payment_status,
        "payment_method": b.payment_method,
        "notes": b.notes,
        "created_at": b.created_at.isoformat() if b.created_at else None,
    }
    if include_financials:
        data.update(
            {
                "price_per_night": str(b.price_per_night),
                "accommodation_amount": str(b.accommodation_amount),
                "additional_charges": str(b.additional_charges),
                "extra_guest_charges": str(b.extra_guest_charges),
                "cleaning_charges": str(b.cleaning_charges),
                "discount_amount": str(b.discount_amount),
                "tax_amount": str(b.tax_amount),
                "total_amount": str(b.total_amount),
                "amount_received": str(b.amount_received),
                "outstanding_amount": str(b.outstanding_amount),
                "commission": {
                    "is_applicable": b.commission.is_applicable,
                    "platform_name": b.commission.platform_name,
                    "commission_type": b.commission.commission_type,
                    "commission_rate": str(b.commission.commission_rate),
                    "calculated_amount": str(b.commission.calculated_amount),
                    "final_amount": str(b.commission.final_amount),
                    "is_overridden": b.commission.is_overridden,
                    "net_amount_after_commission": str(b.commission.net_amount_after_commission),
                }
                if b.commission
                else None,
                "payments": [
                    {
                        "id": p.id,
                        "amount": str(p.amount),
                        "payment_date": p.payment_date.isoformat(),
                        "payment_method": p.payment_method,
                        "reference_number": p.reference_number,
                        "notes": p.notes,
                    }
                    for p in (b.payments or [])
                ],
            }
        )
    if invoices_list is not None:
        data["invoices"] = invoices_list
    return data


def _validate_room_allocation(
    db: Session,
    room_ids: List[str],
    check_in_date: date,
    check_out_date: date,
    booking_status: str,
    exclude_booking_id: Optional[str] = None,
) -> List[Room]:
    rooms = db.query(Room).filter(Room.id.in_(room_ids), Room.deleted_at.is_(None)).all()
    if len(rooms) != len(set(room_ids)):
        raise HTTPException(status_code=404, detail="One or more selected rooms do not exist.")

    if booking_status in ACTIVE_BOOKING_STATUSES:
        for rm in rooms:
            if rm.status in {"maintenance", "out_of_service"}:
                raise HTTPException(
                    status_code=409,
                    detail=f"Room {rm.room_number} ({rm.room_name}) is currently {rm.status.replace('_', ' ')}.",
                )
        booked_ids = get_overlapping_room_ids(db, check_in_date, check_out_date, exclude_booking_id)
        conflicts = [rm.room_number for rm in rooms if rm.id in booked_ids]
        if conflicts:
            raise HTTPException(
                status_code=409,
                detail=f"Room(s) {', '.join(conflicts)} already have an overlapping reservation for those dates.",
            )
    return rooms


@router.get("")
def list_bookings(
    search: Optional[str] = None,
    source: Optional[str] = None,
    status: Optional[str] = None,
    check_in_from: Optional[date] = None,
    check_in_to: Optional[date] = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission("bookings", "view")),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Booking)
        .options(
            joinedload(Booking.guest),
            joinedload(Booking.rooms).joinedload(BookingRoom.room),
            joinedload(Booking.commission),
            joinedload(Booking.payments),
        )
        .filter(Booking.deleted_at.is_(None))
    )
    if source:
        q = q.filter(Booking.booking_source == source)
    if status:
        q = q.filter(Booking.status == status)
    if check_in_from:
        q = q.filter(Booking.check_in_date >= check_in_from)
    if check_in_to:
        q = q.filter(Booking.check_in_date <= check_in_to)
    if search:
        term = f"%{search.strip()}%"
        q = q.join(Guest, Booking.guest_id == Guest.id).filter(
            or_(
                Booking.booking_reference.ilike(term),
                Booking.external_reference.ilike(term),
                Booking.booking_source.ilike(term),
                Guest.full_name.ilike(term),
                Guest.phone.ilike(term),
            )
        )

    total = q.count()
    bookings = q.order_by(Booking.check_in_date.desc(), Booking.created_at.desc()).offset(offset).limit(limit).all()
    can_view_fin = has_permission(current_user, "reports", "view") or (
        current_user.role and current_user.role.name == "super_admin"
    ) or has_permission(current_user, "invoices", "view")
    return {"items": [_serialize_booking(b, include_financials=can_view_fin) for b in bookings], "total": total}


@router.get("/calendar")
def booking_calendar(
    start_date: date = Query(...),
    end_date: date = Query(...),
    property_id: Optional[str] = None,
    current_user: User = Depends(require_permission("calendar", "view")),
    db: Session = Depends(get_db),
):
    rooms_q = db.query(Room).filter(Room.deleted_at.is_(None))
    if property_id:
        rooms_q = rooms_q.filter(Room.property_id == property_id)
    rooms = rooms_q.order_by(Room.room_number.asc()).all()

    bookings = (
        db.query(Booking)
        .options(joinedload(Booking.guest), joinedload(Booking.rooms))
        .filter(
            Booking.deleted_at.is_(None),
            Booking.check_in_date <= end_date,
            Booking.check_out_date >= start_date,
        )
        .all()
    )
    return {
        "rooms": [
            {
                "id": r.id,
                "room_number": r.room_number,
                "room_name": r.room_name,
                "room_type": r.room_type,
                "status": r.status,
            }
            for r in rooms
        ],
        "events": [
            {
                "booking_id": b.id,
                "booking_reference": b.booking_reference,
                "guest_name": b.guest.full_name if b.guest else "",
                "booking_source": b.booking_source,
                "status": b.status,
                "payment_status": b.payment_status,
                "check_in_date": b.check_in_date.isoformat(),
                "check_out_date": b.check_out_date.isoformat(),
                "room_ids": [br.room_id for br in b.rooms],
            }
            for b in bookings
        ],
    }


@router.post("", status_code=201)
def create_booking(
    payload: BookingCreateRequest,
    current_user: User = Depends(require_permission("bookings", "create")),
    db: Session = Depends(get_db),
):
    if payload.booking_source not in VALID_BOOKING_SOURCES:
        raise HTTPException(status_code=400, detail="Invalid booking source.")
    if payload.status not in VALID_BOOKING_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid booking status.")

    prop = db.query(Property).options(joinedload(Property.settings)).filter(Property.id == payload.property_id).first()
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found.")

    nights = calculate_nights(payload.check_in_date, payload.check_out_date)
    rooms = _validate_room_allocation(db, payload.room_ids, payload.check_in_date, payload.check_out_date, payload.status)

    # Resolve or create guest
    if payload.guest_id:
        guest = db.query(Guest).filter(Guest.id == payload.guest_id, Guest.deleted_at.is_(None)).first()
        if not guest:
            raise HTTPException(status_code=404, detail="Selected guest not found.")
    elif payload.new_guest:
        email_clean = payload.new_guest.email.strip().lower() if payload.new_guest.email else None
        phone_clean = payload.new_guest.phone.strip()
        existing = db.query(Guest).filter(Guest.phone == phone_clean, Guest.deleted_at.is_(None)).first()
        if existing:
            guest = existing
        else:
            guest = Guest(
                full_name=payload.new_guest.full_name.strip(),
                phone=phone_clean,
                email=email_clean,
                country=payload.new_guest.country,
            )
            db.add(guest)
            db.flush()
    else:
        raise HTTPException(status_code=422, detail="Please select an existing guest or enter new guest details.")

    fin = calculate_booking_financials(
        nights=nights,
        price_per_night=payload.price_per_night,
        num_rooms=len(rooms),
        additional_charges=payload.additional_charges,
        extra_guest_charges=payload.extra_guest_charges,
        cleaning_charges=payload.cleaning_charges,
        discount_amount=payload.discount_amount,
        tax_amount=payload.tax_amount,
        amount_received=payload.amount_received,
    )

    comm = calculate_commission(
        booking_source=payload.booking_source,
        total_amount=fin["total_amount"],  # type: ignore[arg-type]
        is_applicable=payload.is_commission_applicable,
        platform_name=payload.platform_name,
        commission_type=payload.commission_type,
        commission_rate=payload.commission_rate,
        manual_final_amount=payload.manual_commission_amount,
    )

    prefix = prop.settings.booking_prefix if prop.settings else "BK"
    booking_ref = next_sequence_number(
        db, prefix, payload.check_in_date.year, model_col=Booking.booking_reference
    )

    booking = Booking(
        booking_reference=booking_ref,
        property_id=prop.id,
        guest_id=guest.id,
        booking_source=payload.booking_source,
        external_reference=payload.external_reference,
        check_in_date=payload.check_in_date,
        check_in_time=payload.check_in_time,
        check_out_date=payload.check_out_date,
        check_out_time=payload.check_out_time,
        nights=nights,
        adults=payload.adults,
        children=payload.children,
        num_rooms=len(rooms),
        status=payload.status,
        price_per_night=money(payload.price_per_night),
        accommodation_amount=fin["accommodation_amount"],
        additional_charges=fin["additional_charges"],
        extra_guest_charges=fin["extra_guest_charges"],
        cleaning_charges=fin["cleaning_charges"],
        discount_amount=fin["discount_amount"],
        tax_amount=fin["tax_amount"],
        total_amount=fin["total_amount"],
        amount_received=fin["amount_received"],
        outstanding_amount=fin["outstanding_amount"],
        payment_method=payload.payment_method,
        payment_status=fin["payment_status"],
        notes=payload.notes,
        created_by=current_user.id,
    )
    db.add(booking)
    db.flush()

    for rm in rooms:
        db.add(
            BookingRoom(
                booking_id=booking.id,
                room_id=rm.id,
                nightly_rate=money(payload.price_per_night),
                check_in_date=payload.check_in_date,
                check_out_date=payload.check_out_date,
            )
        )
        if payload.status == "checked_in":
            rm.status = "occupied"

    if fin["amount_received"] > Decimal("0.00"):  # type: ignore[operator]
        db.add(
            BookingPayment(
                booking_id=booking.id,
                amount=fin["amount_received"],
                payment_date=date.today(),
                payment_method=payload.payment_method or "cash",
                reference_number=payload.external_reference or booking_ref,
                notes="Initial booking payment",
                recorded_by=current_user.id,
            )
        )

    db.add(BookingCommission(booking_id=booking.id, **comm))
    record_audit(
        db,
        current_user.id,
        "CREATE_BOOKING",
        "booking",
        booking.id,
        new_values={"booking_reference": booking_ref, "total_amount": fin["total_amount"]},
    )
    db.commit()

    return get_booking_detail(booking.id, current_user, db)


@router.get("/{booking_id}")
def get_booking_detail(
    booking_id: str,
    current_user: User = Depends(require_permission("bookings", "view")),
    db: Session = Depends(get_db),
):
    booking = (
        db.query(Booking)
        .options(
            joinedload(Booking.guest),
            joinedload(Booking.rooms).joinedload(BookingRoom.room),
            joinedload(Booking.commission),
            joinedload(Booking.payments),
        )
        .filter(Booking.id == booking_id, Booking.deleted_at.is_(None))
        .first()
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")

    invoices = (
        db.query(Invoice)
        .filter(Invoice.booking_id == booking.id)
        .order_by(Invoice.generated_at.desc())
        .all()
    )
    inv_summary = [
        {
            "id": inv.id,
            "invoice_number": inv.invoice_number,
            "invoice_type": inv.invoice_type,
            "issue_date": inv.issue_date.isoformat(),
            "status": inv.status,
            "payment_status": inv.payment_status,
            "total_amount": str(inv.total_amount),
            "amount_paid": str(inv.amount_paid),
            "outstanding_balance": str(inv.outstanding_balance),
        }
        for inv in invoices
    ]
    return _serialize_booking(booking, include_financials=True, invoices_list=inv_summary)


@router.patch("/{booking_id}")
def update_booking(
    booking_id: str,
    payload: BookingUpdateRequest,
    current_user: User = Depends(require_permission("bookings", "edit")),
    db: Session = Depends(get_db),
):
    booking = (
        db.query(Booking)
        .options(joinedload(Booking.rooms), joinedload(Booking.commission))
        .filter(Booking.id == booking_id, Booking.deleted_at.is_(None))
        .first()
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")

    new_ci = payload.check_in_date or booking.check_in_date
    new_co = payload.check_out_date or booking.check_out_date
    new_status = payload.status or booking.status
    new_room_ids = payload.room_ids if payload.room_ids is not None else [br.room_id for br in booking.rooms]

    if new_status not in VALID_BOOKING_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid booking status.")

    nights = calculate_nights(new_ci, new_co)
    rooms = _validate_room_allocation(
        db, new_room_ids, new_ci, new_co, new_status, exclude_booking_id=booking.id
    )

    if payload.booking_source:
        if payload.booking_source not in VALID_BOOKING_SOURCES:
            raise HTTPException(status_code=400, detail="Invalid booking source.")
        booking.booking_source = payload.booking_source
    if payload.external_reference is not None:
        booking.external_reference = payload.external_reference
    booking.check_in_date = new_ci
    booking.check_out_date = new_co
    if payload.check_in_time:
        booking.check_in_time = payload.check_in_time
    if payload.check_out_time:
        booking.check_out_time = payload.check_out_time
    booking.nights = nights
    if payload.adults is not None:
        booking.adults = payload.adults
    if payload.children is not None:
        booking.children = payload.children
    booking.num_rooms = len(rooms)
    booking.status = new_status
    if payload.payment_method is not None:
        booking.payment_method = payload.payment_method
    if payload.notes is not None:
        booking.notes = payload.notes

    fin = calculate_booking_financials(
        nights=nights,
        price_per_night=payload.price_per_night if payload.price_per_night is not None else booking.price_per_night,
        num_rooms=len(rooms),
        additional_charges=payload.additional_charges if payload.additional_charges is not None else booking.additional_charges,
        extra_guest_charges=payload.extra_guest_charges if payload.extra_guest_charges is not None else booking.extra_guest_charges,
        cleaning_charges=payload.cleaning_charges if payload.cleaning_charges is not None else booking.cleaning_charges,
        discount_amount=payload.discount_amount if payload.discount_amount is not None else booking.discount_amount,
        tax_amount=payload.tax_amount if payload.tax_amount is not None else booking.tax_amount,
        amount_received=booking.amount_received,
    )
    booking.price_per_night = money(payload.price_per_night if payload.price_per_night is not None else booking.price_per_night)
    booking.accommodation_amount = fin["accommodation_amount"]
    booking.additional_charges = fin["additional_charges"]
    booking.extra_guest_charges = fin["extra_guest_charges"]
    booking.cleaning_charges = fin["cleaning_charges"]
    booking.discount_amount = fin["discount_amount"]
    booking.tax_amount = fin["tax_amount"]
    booking.total_amount = fin["total_amount"]
    booking.outstanding_amount = fin["outstanding_amount"]
    booking.payment_status = fin["payment_status"]

    # Update assigned rooms
    db.query(BookingRoom).filter(BookingRoom.booking_id == booking.id).delete()
    for rm in rooms:
        db.add(
            BookingRoom(
                booking_id=booking.id,
                room_id=rm.id,
                nightly_rate=booking.price_per_night,
                check_in_date=new_ci,
                check_out_date=new_co,
            )
        )

    # Recalculate or update commission
    existing_comm = booking.commission
    comm_data = calculate_commission(
        booking_source=booking.booking_source,
        total_amount=booking.total_amount,
        is_applicable=payload.is_commission_applicable
        if payload.is_commission_applicable is not None
        else (existing_comm.is_applicable if existing_comm else None),
        platform_name=payload.platform_name
        if payload.platform_name is not None
        else (existing_comm.platform_name if existing_comm else None),
        commission_type=payload.commission_type
        if payload.commission_type is not None
        else (existing_comm.commission_type if existing_comm else "percentage"),
        commission_rate=payload.commission_rate
        if payload.commission_rate is not None
        else (existing_comm.commission_rate if existing_comm else Decimal("0.00")),
        manual_final_amount=payload.manual_commission_amount,
    )
    if existing_comm:
        for k, v in comm_data.items():
            setattr(existing_comm, k, v)
    else:
        db.add(BookingCommission(booking_id=booking.id, **comm_data))

    record_audit(db, current_user.id, "UPDATE_BOOKING", "booking", booking.id, new_values={"status": booking.status, "total_amount": booking.total_amount})
    db.commit()
    return get_booking_detail(booking.id, current_user, db)


@router.post("/{booking_id}/check-in")
def check_in_booking(
    booking_id: str,
    current_user: User = Depends(require_permission("bookings", "edit")),
    db: Session = Depends(get_db),
):
    booking = db.query(Booking).options(joinedload(Booking.rooms).joinedload(BookingRoom.room)).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")
    if booking.status in {"cancelled", "no_show", "checked_out"}:
        raise HTTPException(status_code=400, detail=f"Cannot check in a booking with status '{booking.status}'.")
    booking.status = "checked_in"
    for br in booking.rooms:
        if br.room:
            br.room.status = "occupied"
    record_audit(db, current_user.id, "CHECK_IN", "booking", booking.id)
    db.commit()
    return get_booking_detail(booking.id, current_user, db)


@router.post("/{booking_id}/check-out")
def check_out_booking(
    booking_id: str,
    current_user: User = Depends(require_permission("bookings", "edit")),
    db: Session = Depends(get_db),
):
    booking = db.query(Booking).options(joinedload(Booking.rooms).joinedload(BookingRoom.room)).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")
    if booking.status in {"cancelled", "no_show"}:
        raise HTTPException(status_code=400, detail=f"Cannot check out a booking with status '{booking.status}'.")
    booking.status = "checked_out"
    for br in booking.rooms:
        if br.room:
            br.room.status = "cleaning"
    record_audit(db, current_user.id, "CHECK_OUT", "booking", booking.id)
    db.commit()
    return get_booking_detail(booking.id, current_user, db)


@router.post("/{booking_id}/cancel")
def cancel_booking(
    booking_id: str,
    payload: CancelBookingRequest,
    current_user: User = Depends(require_permission("bookings", "edit")),
    db: Session = Depends(get_db),
):
    booking = db.query(Booking).options(joinedload(Booking.rooms).joinedload(BookingRoom.room)).filter(Booking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")
    if booking.status == "checked_out":
        raise HTTPException(status_code=400, detail="Cannot cancel a completed stay.")

    was_checked_in = booking.status == "checked_in"
    booking.status = "cancelled"
    booking.cancelled_at = datetime.now(timezone.utc)
    booking.cancellation_reason = payload.reason
    if was_checked_in:
        for br in booking.rooms:
            if br.room and br.room.status == "occupied":
                br.room.status = "available"
    record_audit(db, current_user.id, "CANCEL_BOOKING", "booking", booking.id, new_values={"reason": payload.reason})
    db.commit()
    return get_booking_detail(booking.id, current_user, db)


@router.post("/{booking_id}/payments")
def record_booking_payment(
    booking_id: str,
    payload: AddBookingPaymentRequest,
    current_user: User = Depends(require_permission("bookings", "edit")),
    db: Session = Depends(get_db),
):
    booking = db.query(Booking).filter(Booking.id == booking_id, Booking.deleted_at.is_(None)).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")
    if booking.status == "cancelled":
        raise HTTPException(status_code=400, detail="Cannot record payment on a cancelled booking.")

    amt = money(payload.amount)
    pay = BookingPayment(
        booking_id=booking.id,
        amount=amt,
        payment_date=payload.payment_date,
        payment_method=payload.payment_method,
        reference_number=payload.reference_number,
        notes=payload.notes,
        recorded_by=current_user.id,
    )
    db.add(pay)

    booking.amount_received = money(Decimal(str(booking.amount_received)) + amt)
    booking.outstanding_amount = max(Decimal("0.00"), money(Decimal(str(booking.total_amount)) - booking.amount_received))
    booking.payment_method = payload.payment_method
    booking.payment_status = "paid" if booking.outstanding_amount == Decimal("0.00") else "partial"
    db.flush()

    from app.modules.booking_payments.router import sync_booking_invoices_payment_status
    sync_booking_invoices_payment_status(db, booking)

    record_audit(
        db,
        current_user.id,
        "RECORD_BOOKING_PAYMENT",
        "booking",
        booking.id,
        new_values={"amount": amt, "method": payload.payment_method},
    )
    db.commit()
    return get_booking_detail(booking.id, current_user, db)


@router.delete("/{booking_id}")
def delete_booking(
    booking_id: str,
    current_user: User = Depends(require_permission("bookings", "delete")),
    db: Session = Depends(get_db),
):
    booking = db.query(Booking).filter(Booking.id == booking_id, Booking.deleted_at.is_(None)).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")
    if booking.status == "checked_in":
        raise HTTPException(
            status_code=400,
            detail="Cannot delete a currently checked-in booking. Check out or cancel it first.",
        )

    has_payments = db.query(BookingPayment.id).filter(BookingPayment.booking_id == booking.id).first() is not None
    if has_payments or Decimal(str(booking.amount_received)) > Decimal("0.00"):
        raise HTTPException(
            status_code=400,
            detail="Cannot delete a booking with recorded payments. Delete those payments first.",
        )

    has_active_invoice = (
        db.query(Invoice.id)
        .filter(Invoice.booking_id == booking.id, Invoice.status != "void")
        .first()
        is not None
    )
    if has_active_invoice:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete a booking with active invoices. Void the invoice(s) first.",
        )

    booking.deleted_at = datetime.now(timezone.utc)
    record_audit(
        db,
        current_user.id,
        "DELETE_BOOKING",
        "booking",
        booking.id,
        old_values={"booking_reference": booking.booking_reference, "status": booking.status},
    )
    db.commit()
    return {"message": "Booking deleted."}
