import csv
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_user, has_permission
from app.models.auth import User
from app.models.booking import Booking, BookingPayment
from app.models.invoice import Invoice
from app.models.property import Property
from app.modules.invoices.router import render_invoice_pdf_bytes
from app.services.audit_service import record_audit
from app.services.financial_service import money
from app.services.storage_service import storage_service

router = APIRouter(prefix="/payments", tags=["Guest & Invoice Payments"])


def _require_payments_access(
    action: str = "view",
    current_user: User = Depends(get_current_user),
) -> User:
    if (
        has_permission(current_user, "payments", action)
        or has_permission(current_user, "invoices", action)
        or has_permission(current_user, "bookings", action)
    ):
        return current_user
    raise HTTPException(status_code=403, detail=f"You do not have permission to {action} payments.")


def _require_view(current_user: User = Depends(get_current_user)) -> User:
    return _require_payments_access("view", current_user)


def _require_create(current_user: User = Depends(get_current_user)) -> User:
    return _require_payments_access("create", current_user)


def _require_delete(current_user: User = Depends(get_current_user)) -> User:
    return _require_payments_access("delete", current_user)


class RecordPaymentRequest(BaseModel):
    booking_id: Optional[str] = None
    invoice_id: Optional[str] = None
    amount: Decimal = Field(gt=0)
    payment_date: date
    payment_method: str = "cash"
    reference_number: Optional[str] = None
    notes: Optional[str] = None


def sync_booking_invoices_payment_status(db: Session, booking: Booking) -> None:
    """Sync payment status & paid amounts on issued invoices for this booking and refresh stored PDFs."""
    invoices = (
        db.query(Invoice)
        .options(joinedload(Invoice.items))
        .filter(Invoice.booking_id == booking.id, Invoice.status == "issued")
        .all()
    )
    if not invoices:
        return

    prop = (
        db.query(Property)
        .options(joinedload(Property.settings))
        .filter(Property.id == booking.property_id)
        .first()
    )
    logo_bytes = None
    if prop and prop.logo_storage_path:
        try:
            logo_bytes = storage_service.download_bytes(prop.logo_storage_path)
        except Exception:
            logo_bytes = None

    for inv in invoices:
        inv.amount_paid = money(booking.amount_received)
        inv.outstanding_balance = max(
            Decimal("0.00"), money(Decimal(str(inv.total_amount)) - inv.amount_paid)
        )
        if inv.outstanding_balance == Decimal("0.00"):
            inv.payment_status = "paid"
        elif inv.amount_paid > Decimal("0.00"):
            inv.payment_status = "partial"
        else:
            inv.payment_status = "unpaid"

        if booking.payment_method:
            inv.payment_method = booking.payment_method
        elif inv.amount_paid == Decimal("0.00"):
            inv.payment_method = None
        if booking.payments:
            inv.payment_reference = booking.payments[-1].reference_number or inv.payment_reference
        elif inv.amount_paid == Decimal("0.00"):
            inv.payment_reference = None

        # Refresh PDF to reflect updated payment status & balance due
        if inv.pdf_storage_path:
            try:
                pdf_bytes = render_invoice_pdf_bytes(db, inv, prop=prop, logo_bytes=logo_bytes)
                storage_service.upload_bytes(inv.pdf_storage_path, pdf_bytes, content_type="application/pdf")
            except Exception:
                pass


def _resolve_period(period: str, date_from: Optional[date], date_to: Optional[date]):
    today = date.today()
    if period == "today":
        return today, today
    if period == "week":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)
    if period == "month":
        return today.replace(day=1), today
    if period == "year":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    if period == "custom" and date_from and date_to:
        return date_from, date_to
    return None, None


@router.get("")
def list_payments_dashboard(
    search: Optional[str] = None,
    method: Optional[str] = None,
    period: str = Query(default="all"),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(_require_view),
    db: Session = Depends(get_db),
):
    prop = db.query(Property).first()
    sym = prop.currency_symbol if prop else "N$"

    start_d, end_d = _resolve_period(period, date_from, date_to)

    all_payments = (
        db.query(BookingPayment)
        .options(joinedload(BookingPayment.booking).joinedload(Booking.guest))
        .order_by(BookingPayment.payment_date.desc(), BookingPayment.created_at.desc())
        .all()
    )

    all_invoices = (
        db.query(Invoice)
        .filter(Invoice.status == "issued")
        .order_by(Invoice.generated_at.desc())
        .all()
    )
    inv_by_booking: dict[str, Invoice] = {}
    for inv in all_invoices:
        if inv.booking_id not in inv_by_booking:
            inv_by_booking[inv.booking_id] = inv

    history = []
    for p in all_payments:
        b = p.booking
        if not b or b.deleted_at is not None:
            continue
        if method and p.payment_method != method:
            continue
        if start_d and p.payment_date < start_d:
            continue
        if end_d and p.payment_date > end_d:
            continue

        linked_inv = inv_by_booking.get(b.id)
        guest_name = b.guest.full_name if b.guest else "Guest"
        inv_num = linked_inv.invoice_number if linked_inv else None

        if search:
            q = search.strip().lower()
            hay = " ".join(
                [
                    inv_num or "",
                    b.booking_reference or "",
                    guest_name,
                    p.reference_number or "",
                    p.payment_method or "",
                ]
            ).lower()
            if q not in hay:
                continue

        is_completed = Decimal(str(b.outstanding_amount)) <= Decimal("0.00")
        history.append(
            {
                "id": p.id,
                "payment_date": p.payment_date.isoformat(),
                "booking_id": b.id,
                "booking_reference": b.booking_reference,
                "invoice_id": linked_inv.id if linked_inv else None,
                "invoice_number": inv_num,
                "guest_id": b.guest_id,
                "guest_name": guest_name,
                "payment_method": p.payment_method,
                "reference_number": p.reference_number,
                "amount": str(money(p.amount)),
                "status": "completed" if is_completed else "partial",
                "notes": p.notes,
            }
        )

    # Awaiting payment list (issued invoices with balance due + active bookings awaiting payment without invoice)
    awaiting_items = []
    bookings_with_awaiting_invoice = set()
    for inv in all_invoices:
        bal = Decimal(str(inv.outstanding_balance))
        if bal > Decimal("0.00"):
            bookings_with_awaiting_invoice.add(inv.booking_id)
            awaiting_items.append(
                {
                    "kind": "invoice",
                    "invoice_id": inv.id,
                    "invoice_number": inv.invoice_number,
                    "booking_id": inv.booking_id,
                    "booking_reference": (inv.stay_snapshot or {}).get("booking_reference", ""),
                    "guest_name": (inv.guest_snapshot or {}).get("full_name", "Guest"),
                    "issue_date": inv.issue_date.isoformat(),
                    "due_date": inv.due_date.isoformat() if inv.due_date else inv.issue_date.isoformat(),
                    "total_amount": str(money(inv.total_amount)),
                    "amount_paid": str(money(inv.amount_paid)),
                    "outstanding_balance": str(money(bal)),
                    "payment_status": inv.payment_status,
                }
            )

    active_unpaid_bookings = (
        db.query(Booking)
        .options(joinedload(Booking.guest))
        .filter(
            Booking.deleted_at.is_(None),
            Booking.status.notin_(["cancelled", "no_show"]),
            Booking.outstanding_amount > 0,
        )
        .order_by(Booking.check_in_date.desc())
        .all()
    )
    for b in active_unpaid_bookings:
        if b.id not in bookings_with_awaiting_invoice and b.id not in inv_by_booking:
            awaiting_items.append(
                {
                    "kind": "booking",
                    "invoice_id": None,
                    "invoice_number": None,
                    "booking_id": b.id,
                    "booking_reference": b.booking_reference,
                    "guest_name": b.guest.full_name if b.guest else "Guest",
                    "issue_date": b.check_in_date.isoformat(),
                    "due_date": b.check_in_date.isoformat(),
                    "total_amount": str(money(b.total_amount)),
                    "amount_paid": str(money(b.amount_received)),
                    "outstanding_balance": str(money(b.outstanding_amount)),
                    "payment_status": b.payment_status,
                }
            )

    collected_listed = sum((Decimal(item["amount"]) for item in history), Decimal("0.00"))
    still_outstanding = sum((Decimal(item["outstanding_balance"]) for item in awaiting_items), Decimal("0.00"))
    invoices_awaiting_count = sum(1 for item in awaiting_items if item["kind"] == "invoice")

    return {
        "currency_symbol": sym,
        "summary": {
            "collected_listed": str(money(collected_listed)),
            "still_outstanding": str(money(still_outstanding)),
            "invoices_awaiting_count": invoices_awaiting_count,
            "total_awaiting_count": len(awaiting_items),
        },
        "payment_history": history,
        "awaiting_payment": awaiting_items,
    }


@router.post("", status_code=201)
def record_payment(
    payload: RecordPaymentRequest,
    current_user: User = Depends(_require_create),
    db: Session = Depends(get_db),
):
    booking_id = payload.booking_id
    if not booking_id and payload.invoice_id:
        inv = db.query(Invoice).filter(Invoice.id == payload.invoice_id).first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invoice not found.")
        booking_id = inv.booking_id

    if not booking_id:
        raise HTTPException(status_code=422, detail="Please select an invoice or booking.")

    booking = (
        db.query(Booking)
        .options(joinedload(Booking.payments))
        .filter(Booking.id == booking_id, Booking.deleted_at.is_(None))
        .first()
    )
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
    db.flush()

    booking.amount_received = money(Decimal(str(booking.amount_received)) + amt)
    booking.outstanding_amount = max(
        Decimal("0.00"), money(Decimal(str(booking.total_amount)) - booking.amount_received)
    )
    booking.payment_method = payload.payment_method
    booking.payment_status = "paid" if booking.outstanding_amount == Decimal("0.00") else "partial"
    db.flush()

    sync_booking_invoices_payment_status(db, booking)

    record_audit(
        db,
        current_user.id,
        "RECORD_GUEST_PAYMENT",
        "booking",
        booking.id,
        new_values={"amount": amt, "method": payload.payment_method, "reference": payload.reference_number},
    )
    db.commit()
    return {"message": "Payment recorded successfully.", "booking_id": booking.id, "payment_id": pay.id}


@router.get("/export")
def export_payments_csv(
    search: Optional[str] = None,
    method: Optional[str] = None,
    period: str = Query(default="all"),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(_require_view),
    db: Session = Depends(get_db),
):
    data = list_payments_dashboard(
        search=search,
        method=method,
        period=period,
        date_from=date_from,
        date_to=date_to,
        current_user=current_user,
        db=db,
    )
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Date", "Invoice", "Booking Ref", "Guest", "Method", "Reference", "Amount", "Status"])
    for row in data["payment_history"]:
        writer.writerow([
            row["payment_date"],
            row["invoice_number"] or "Uninvoiced",
            row["booking_reference"],
            row["guest_name"],
            row["payment_method"],
            row["reference_number"] or "",
            row["amount"],
            row["status"],
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="easystay_payments_history.csv"'},
    )


@router.delete("/{payment_id}")
def delete_guest_payment(
    payment_id: str,
    current_user: User = Depends(_require_delete),
    db: Session = Depends(get_db),
):
    pay = db.query(BookingPayment).filter(BookingPayment.id == payment_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payment record not found.")

    booking = (
        db.query(Booking)
        .options(joinedload(Booking.payments))
        .filter(Booking.id == pay.booking_id, Booking.deleted_at.is_(None))
        .first()
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Associated booking not found.")

    old_vals = {
        "payment_id": pay.id,
        "amount": money(pay.amount),
        "method": pay.payment_method,
        "reference": pay.reference_number,
    }
    db.delete(pay)
    db.flush()

    remaining = (
        db.query(BookingPayment)
        .filter(BookingPayment.booking_id == booking.id)
        .order_by(BookingPayment.payment_date.asc(), BookingPayment.created_at.asc())
        .all()
    )
    new_received = money(sum((Decimal(str(p.amount)) for p in remaining), Decimal("0.00")))
    booking.amount_received = new_received
    booking.outstanding_amount = max(
        Decimal("0.00"), money(Decimal(str(booking.total_amount)) - new_received)
    )
    if booking.outstanding_amount == Decimal("0.00"):
        booking.payment_status = "paid"
    elif new_received > Decimal("0.00"):
        booking.payment_status = "partial"
    else:
        booking.payment_status = "unpaid"
    booking.payment_method = remaining[-1].payment_method if remaining else None
    db.flush()
    db.refresh(booking)

    sync_booking_invoices_payment_status(db, booking)
    record_audit(db, current_user.id, "DELETE_GUEST_PAYMENT", "booking", booking.id, old_values=old_vals)
    db.commit()
    return {"message": "Payment deleted.", "booking_id": booking.id}
