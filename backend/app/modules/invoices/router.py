from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_permission
from app.models.auth import User
from app.models.booking import Booking, BookingRoom
from app.models.invoice import Invoice, InvoiceItem
from app.models.property import Property
from app.services.audit_service import record_audit
from app.services.financial_service import money
from app.services.pdf_service import generate_invoice_pdf
from app.services.sequence_service import next_sequence_number
from app.services.storage_service import storage_service

router = APIRouter(tags=["Invoices"])


class GenerateInvoiceRequest(BaseModel):
    idempotency_key: Optional[str] = None
    notes: Optional[str] = None
    terms_and_conditions: Optional[str] = None
    payment_reference: Optional[str] = None
    due_date: Optional[date] = None


class VoidInvoiceRequest(BaseModel):
    reason: str


class ReviseInvoiceRequest(BaseModel):
    reason: str
    notes: Optional[str] = None
    terms_and_conditions: Optional[str] = None


def render_invoice_pdf_bytes(
    db: Session,
    inv: Invoice,
    prop: Optional[Property] = None,
    logo_bytes: Optional[bytes] = None,
) -> bytes:
    """Render PDF bytes from an Invoice ORM model using its stored snapshots."""
    if prop is None:
        prop = (
            db.query(Property)
            .options(joinedload(Property.settings))
            .filter(Property.id == inv.property_id)
            .first()
        )
    if logo_bytes is None and prop and prop.logo_storage_path:
        try:
            logo_bytes = storage_service.download_bytes(prop.logo_storage_path)
        except Exception:
            logo_bytes = None

    items_payload = [
        {
            "description": it.description,
            "quantity": it.quantity,
            "unit_price": it.unit_price,
            "amount": it.amount,
            "item_type": it.item_type,
        }
        for it in (inv.items or [])
    ]
    return generate_invoice_pdf(
        invoice_data={
            "invoice_number": inv.invoice_number,
            "invoice_type": inv.invoice_type,
            "status": inv.status,
            "issue_date": inv.issue_date.isoformat(),
            "due_date": inv.due_date.isoformat() if inv.due_date else None,
            "payment_status": inv.payment_status,
            "currency": inv.currency,
            "currency_symbol": inv.currency_symbol,
            "subtotal": inv.subtotal,
            "discount_amount": inv.discount_amount,
            "tax_amount": inv.tax_amount,
            "total_amount": inv.total_amount,
            "amount_paid": inv.amount_paid,
            "outstanding_balance": inv.outstanding_balance,
            "payment_method": inv.payment_method,
            "payment_reference": inv.payment_reference,
            "property_snapshot": inv.property_snapshot,
            "guest_snapshot": inv.guest_snapshot,
            "stay_snapshot": inv.stay_snapshot,
            "notes": inv.notes,
            "terms_and_conditions": inv.terms_and_conditions,
            "void_reason": inv.void_reason,
            "footer_note": prop.settings.invoice_footer_note if prop and prop.settings else None,
        },
        items=items_payload,
        logo_bytes=logo_bytes,
    )


def _serialize_invoice(inv: Invoice) -> dict:
    return {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "booking_id": inv.booking_id,
        "booking_reference": inv.stay_snapshot.get("booking_reference") if inv.stay_snapshot else None,
        "property_id": inv.property_id,
        "guest_id": inv.guest_id,
        "invoice_type": inv.invoice_type,
        "parent_invoice_id": inv.parent_invoice_id,
        "issue_date": inv.issue_date.isoformat(),
        "due_date": inv.due_date.isoformat() if inv.due_date else None,
        "status": inv.status,
        "payment_status": inv.payment_status,
        "currency": inv.currency,
        "currency_symbol": inv.currency_symbol,
        "subtotal": str(inv.subtotal),
        "discount_amount": str(inv.discount_amount),
        "tax_amount": str(inv.tax_amount),
        "total_amount": str(inv.total_amount),
        "amount_paid": str(inv.amount_paid),
        "outstanding_balance": str(inv.outstanding_balance),
        "payment_method": inv.payment_method,
        "payment_reference": inv.payment_reference,
        "property_snapshot": inv.property_snapshot,
        "guest_snapshot": inv.guest_snapshot,
        "stay_snapshot": inv.stay_snapshot,
        "notes": inv.notes,
        "terms_and_conditions": inv.terms_and_conditions,
        "pdf_storage_path": inv.pdf_storage_path,
        "generated_by": inv.generated_by,
        "generated_at": inv.generated_at.isoformat() if inv.generated_at else None,
        "void_reason": inv.void_reason,
        "voided_at": inv.voided_at.isoformat() if inv.voided_at else None,
        "items": [
            {
                "id": it.id,
                "sort_order": it.sort_order,
                "description": it.description,
                "quantity": str(it.quantity),
                "unit_price": str(it.unit_price),
                "amount": str(it.amount),
                "item_type": it.item_type,
            }
            for it in (inv.items or [])
        ],
    }


def _build_invoice_from_booking(
    db: Session,
    booking: Booking,
    prop: Property,
    user: User,
    invoice_type: str = "standard",
    parent_invoice_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    notes: Optional[str] = None,
    terms_and_conditions: Optional[str] = None,
    payment_reference: Optional[str] = None,
    due_date: Optional[date] = None,
) -> Invoice:
    prefix = prop.settings.invoice_prefix if prop.settings else "INV"
    today = date.today()
    invoice_number = next_sequence_number(db, prefix, today.year, model_col=Invoice.invoice_number)

    prop_snapshot = {
        "name": prop.name,
        "address": prop.address,
        "city": prop.city,
        "country": prop.country,
        "contact_number": prop.contact_number,
        "email": prop.email,
        "tax_id": prop.tax_id,
        "registration_no": prop.registration_no,
        "website": prop.website,
        "bank_name": prop.bank_name,
        "bank_account_name": prop.bank_account_name,
        "bank_account_number": prop.bank_account_number,
    }
    guest_snapshot = {
        "full_name": booking.guest.full_name if booking.guest else "",
        "email": booking.guest.email if booking.guest else None,
        "phone": booking.guest.phone if booking.guest else "",
        "address": booking.guest.address if booking.guest else None,
    }
    room_labels = [
        f"Room {br.room.room_number} ({br.room.room_type})"
        for br in (booking.rooms or [])
        if br.room
    ]
    stay_snapshot = {
        "booking_reference": booking.booking_reference,
        "booking_source": booking.booking_source,
        "rooms": room_labels,
        "room_summary": ", ".join(room_labels),
        "check_in_date": booking.check_in_date.isoformat(),
        "check_in_time": booking.check_in_time,
        "check_out_date": booking.check_out_date.isoformat(),
        "check_out_time": booking.check_out_time,
        "nights": booking.nights,
        "adults": booking.adults,
        "children": booking.children,
    }

    items_data = [
        {
            "sort_order": 1,
            "description": f"Accommodation — {', '.join(room_labels) or 'Standard Unit'}",
            "quantity": Decimal(booking.nights * max(1, booking.num_rooms)),
            "unit_price": money(booking.price_per_night),
            "amount": money(booking.accommodation_amount),
            "item_type": "room",
        }
    ]
    order_idx = 2
    if Decimal(str(booking.additional_charges)) > 0:
        items_data.append(
            {
                "sort_order": order_idx,
                "description": "Additional Services",
                "quantity": Decimal("1.00"),
                "unit_price": money(booking.additional_charges),
                "amount": money(booking.additional_charges),
                "item_type": "service",
            }
        )
        order_idx += 1
    if Decimal(str(booking.extra_guest_charges)) > 0:
        items_data.append(
            {
                "sort_order": order_idx,
                "description": "Extra Guest Charges",
                "quantity": Decimal("1.00"),
                "unit_price": money(booking.extra_guest_charges),
                "amount": money(booking.extra_guest_charges),
                "item_type": "extra_guest",
            }
        )
        order_idx += 1
    if Decimal(str(booking.cleaning_charges)) > 0:
        items_data.append(
            {
                "sort_order": order_idx,
                "description": "Cleaning Charges",
                "quantity": Decimal("1.00"),
                "unit_price": money(booking.cleaning_charges),
                "amount": money(booking.cleaning_charges),
                "item_type": "cleaning",
            }
        )

    subtotal = money(
        Decimal(str(booking.accommodation_amount))
        + Decimal(str(booking.additional_charges))
        + Decimal(str(booking.extra_guest_charges))
        + Decimal(str(booking.cleaning_charges))
    )

    last_pay_ref = payment_reference
    if not last_pay_ref and booking.payments:
        last_pay_ref = booking.payments[-1].reference_number

    terms = terms_and_conditions or (prop.settings.invoice_terms if prop.settings else None)

    inv = Invoice(
        invoice_number=invoice_number,
        booking_id=booking.id,
        property_id=prop.id,
        guest_id=booking.guest_id,
        invoice_type=invoice_type,
        parent_invoice_id=parent_invoice_id,
        idempotency_key=idempotency_key,
        issue_date=today,
        due_date=due_date or booking.check_in_date,
        status="issued",
        payment_status=booking.payment_status,
        currency=prop.currency,
        currency_symbol=prop.currency_symbol,
        subtotal=subtotal,
        discount_amount=money(booking.discount_amount),
        tax_amount=money(booking.tax_amount),
        total_amount=money(booking.total_amount),
        amount_paid=money(booking.amount_received),
        outstanding_balance=money(booking.outstanding_amount),
        payment_method=booking.payment_method,
        payment_reference=last_pay_ref,
        property_snapshot=prop_snapshot,
        guest_snapshot=guest_snapshot,
        stay_snapshot=stay_snapshot,
        notes=notes,
        terms_and_conditions=terms,
        generated_by=user.id,
        generated_at=datetime.now(timezone.utc),
    )
    db.add(inv)
    db.flush()

    for it in items_data:
        db.add(InvoiceItem(invoice_id=inv.id, **it))
    db.flush()
    db.refresh(inv)

    pdf_bytes = render_invoice_pdf_bytes(db, inv, prop=prop)

    storage_path = f"invoices/{today.year}/{inv.invoice_number}.pdf"
    storage_service.upload_bytes(storage_path, pdf_bytes, content_type="application/pdf")
    inv.pdf_storage_path = storage_path
    db.flush()
    return inv


@router.get("/invoices")
def list_invoices(
    search: Optional[str] = None,
    status: Optional[str] = None,
    payment_status: Optional[str] = None,
    booking_id: Optional[str] = None,
    guest_id: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_permission("invoices", "view")),
    db: Session = Depends(get_db),
):
    from app.models.property import Guest

    q = (
        db.query(Invoice)
        .options(joinedload(Invoice.items), joinedload(Invoice.booking), joinedload(Invoice.guest))
    )
    if status:
        q = q.filter(Invoice.status == status)
    if payment_status:
        q = q.filter(Invoice.payment_status == payment_status)
    if booking_id:
        q = q.filter(Invoice.booking_id == booking_id)
    if guest_id:
        q = q.filter(Invoice.guest_id == guest_id)
    if date_from:
        q = q.filter(Invoice.issue_date >= date_from)
    if date_to:
        q = q.filter(Invoice.issue_date <= date_to)
    if search:
        term = f"%{search.strip()}%"
        q = q.outerjoin(Guest, Invoice.guest_id == Guest.id).outerjoin(Booking, Invoice.booking_id == Booking.id).filter(
            or_(
                Invoice.invoice_number.ilike(term),
                Invoice.payment_reference.ilike(term),
                Guest.full_name.ilike(term),
                Guest.phone.ilike(term),
                Guest.email.ilike(term),
                Booking.booking_reference.ilike(term),
            )
        )
    all_matching = q.order_by(Invoice.generated_at.desc()).all()
    total = len(all_matching)
    page_items = all_matching[offset : offset + limit]

    active_invs = [i for i in all_matching if i.status != "void"]
    total_invoiced = sum((Decimal(str(i.total_amount)) for i in active_invs), Decimal("0.00"))
    total_collected = sum((Decimal(str(i.amount_paid)) for i in active_invs), Decimal("0.00"))
    total_outstanding = sum((Decimal(str(i.outstanding_balance)) for i in active_invs), Decimal("0.00"))
    paid_count = sum(1 for i in active_invs if i.payment_status == "paid")
    awaiting_count = sum(1 for i in active_invs if Decimal(str(i.outstanding_balance)) > 0)

    return {
        "items": [_serialize_invoice(i) for i in page_items],
        "total": total,
        "summary": {
            "total_invoiced": str(money(total_invoiced)),
            "total_collected": str(money(total_collected)),
            "total_outstanding": str(money(total_outstanding)),
            "paid_count": paid_count,
            "awaiting_count": awaiting_count,
        },
    }


@router.post("/bookings/{booking_id}/invoices", status_code=201)
def generate_booking_invoice(
    booking_id: str,
    payload: GenerateInvoiceRequest,
    current_user: User = Depends(require_permission("invoices", "create")),
    db: Session = Depends(get_db),
):
    # Prevent duplicate creation from double clicks via idempotency key
    if payload.idempotency_key:
        existing = (
            db.query(Invoice)
            .options(joinedload(Invoice.items))
            .filter(Invoice.idempotency_key == payload.idempotency_key)
            .first()
        )
        if existing:
            return _serialize_invoice(existing)

    booking = (
        db.query(Booking)
        .options(
            joinedload(Booking.guest),
            joinedload(Booking.rooms).joinedload(BookingRoom.room),
            joinedload(Booking.payments),
        )
        .filter(Booking.id == booking_id, Booking.deleted_at.is_(None))
        .first()
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found.")

    prop = (
        db.query(Property)
        .options(joinedload(Property.settings))
        .filter(Property.id == booking.property_id)
        .first()
    )
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found.")

    inv = _build_invoice_from_booking(
        db=db,
        booking=booking,
        prop=prop,
        user=current_user,
        invoice_type="standard",
        idempotency_key=payload.idempotency_key,
        notes=payload.notes,
        terms_and_conditions=payload.terms_and_conditions,
        payment_reference=payload.payment_reference,
        due_date=payload.due_date,
    )
    record_audit(
        db,
        current_user.id,
        "GENERATE_INVOICE",
        "invoice",
        inv.id,
        new_values={"invoice_number": inv.invoice_number, "total_amount": inv.total_amount},
    )
    db.commit()
    db.refresh(inv)
    return _serialize_invoice(inv)


@router.get("/invoices/{invoice_id}")
def get_invoice(
    invoice_id: str,
    current_user: User = Depends(require_permission("invoices", "view")),
    db: Session = Depends(get_db),
):
    inv = db.query(Invoice).options(joinedload(Invoice.items)).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return _serialize_invoice(inv)


@router.get("/invoices/{invoice_id}/download-url")
def get_invoice_signed_url(
    invoice_id: str,
    request: Request,
    current_user: User = Depends(require_permission("invoices", "view")),
    db: Session = Depends(get_db),
):
    inv = db.query(Invoice).options(joinedload(Invoice.items)).filter(Invoice.id == invoice_id).first()
    if not inv or not inv.pdf_storage_path:
        raise HTTPException(status_code=404, detail="Invoice PDF not found.")
    try:
        pdf_bytes = render_invoice_pdf_bytes(db, inv)
        storage_service.upload_bytes(inv.pdf_storage_path, pdf_bytes, content_type="application/pdf")
    except Exception:
        pass
    base_url = str(request.base_url).rstrip("/")
    signed_url = storage_service.create_signed_url(inv.pdf_storage_path, expires_in=120, base_api_url=base_url)
    return {"signed_url": signed_url, "invoice_number": inv.invoice_number}


@router.get("/invoices/{invoice_id}/pdf")
def download_invoice_pdf(
    invoice_id: str,
    current_user: User = Depends(require_permission("invoices", "view")),
    db: Session = Depends(get_db),
):
    inv = db.query(Invoice).options(joinedload(Invoice.items)).filter(Invoice.id == invoice_id).first()
    if not inv or not inv.pdf_storage_path:
        raise HTTPException(status_code=404, detail="Invoice PDF not found.")
    try:
        pdf_bytes = render_invoice_pdf_bytes(db, inv)
        storage_service.upload_bytes(inv.pdf_storage_path, pdf_bytes, content_type="application/pdf")
    except Exception:
        try:
            pdf_bytes = storage_service.download_bytes(inv.pdf_storage_path)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Stored invoice PDF missing.")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{inv.invoice_number}.pdf"'},
    )


@router.post("/invoices/{invoice_id}/void")
def void_invoice(
    invoice_id: str,
    payload: VoidInvoiceRequest,
    current_user: User = Depends(require_permission("invoices", "edit")),
    db: Session = Depends(get_db),
):
    inv = db.query(Invoice).options(joinedload(Invoice.items)).filter(Invoice.id == invoice_id).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    if inv.status == "void":
        raise HTTPException(status_code=400, detail="Invoice is already voided.")

    inv.status = "void"
    inv.void_reason = payload.reason
    inv.voided_at = datetime.now(timezone.utc)
    inv.voided_by = current_user.id

    record_audit(db, current_user.id, "VOID_INVOICE", "invoice", inv.id, new_values={"reason": payload.reason})
    db.commit()
    db.refresh(inv)
    return _serialize_invoice(inv)


@router.post("/invoices/{invoice_id}/revise", status_code=201)
def revise_invoice(
    invoice_id: str,
    payload: ReviseInvoiceRequest,
    current_user: User = Depends(require_permission("invoices", "create")),
    db: Session = Depends(get_db),
):
    """Void original invoice with reason and issue a controlled revised invoice from latest booking figures."""
    old_inv = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if not old_inv:
        raise HTTPException(status_code=404, detail="Original invoice not found.")

    if old_inv.status == "issued":
        old_inv.status = "void"
        old_inv.void_reason = f"Superseded by revised invoice: {payload.reason}"
        old_inv.voided_at = datetime.now(timezone.utc)
        old_inv.voided_by = current_user.id

    booking = (
        db.query(Booking)
        .options(
            joinedload(Booking.guest),
            joinedload(Booking.rooms).joinedload(BookingRoom.room),
            joinedload(Booking.payments),
        )
        .filter(Booking.id == old_inv.booking_id)
        .first()
    )
    prop = (
        db.query(Property)
        .options(joinedload(Property.settings))
        .filter(Property.id == old_inv.property_id)
        .first()
    )
    if not booking or not prop:
        raise HTTPException(status_code=404, detail="Associated booking or property not found.")

    new_inv = _build_invoice_from_booking(
        db=db,
        booking=booking,
        prop=prop,
        user=current_user,
        invoice_type="revised",
        parent_invoice_id=old_inv.id,
        notes=payload.notes or old_inv.notes,
        terms_and_conditions=payload.terms_and_conditions or old_inv.terms_and_conditions,
    )
    record_audit(
        db,
        current_user.id,
        "REVISE_INVOICE",
        "invoice",
        new_inv.id,
        old_values={"parent_invoice": old_inv.invoice_number},
        new_values={"new_invoice": new_inv.invoice_number, "reason": payload.reason},
    )
    db.commit()
    db.refresh(new_inv)
    return _serialize_invoice(new_inv)
