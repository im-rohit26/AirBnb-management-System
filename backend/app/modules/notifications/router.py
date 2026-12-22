from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_user, require_super_admin
from app.models.auth import User
from app.models.booking import Booking
from app.models.operations import AuditLog, Notification
from app.models.property import Room
from app.models.staff import Staff, StaffAttendance, StaffPayment

router = APIRouter(tags=["Notifications & Audit Logs"])


@router.get("/notifications")
def list_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    today = date.today()
    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    upcoming_end = today + timedelta(days=3)
    cancelled_cutoff = now_utc - timedelta(days=7)
    alerts: List[dict] = []

    bookings = (
        db.query(Booking)
        .options(joinedload(Booking.guest))
        .filter(
            Booking.deleted_at.is_(None),
            or_(
                and_(Booking.check_in_date == today, Booking.status == "confirmed"),
                and_(Booking.check_out_date == today, Booking.status == "checked_in"),
                and_(
                    Booking.status.in_(["confirmed", "checked_in", "checked_out"]),
                    Booking.outstanding_amount > 0,
                ),
                and_(
                    Booking.status == "confirmed",
                    Booking.check_in_date > today,
                    Booking.check_in_date <= upcoming_end,
                ),
                and_(
                    Booking.status == "cancelled",
                    Booking.cancelled_at.isnot(None),
                    Booking.cancelled_at >= cancelled_cutoff,
                ),
            ),
        )
        .all()
    )

    for b in bookings:
        g_name = b.guest.full_name if b.guest else "Guest"
        if b.check_in_date == today and b.status == "confirmed":
            alerts.append(
                {
                    "id": f"dyn-ci-{b.id}",
                    "type": "today_checkin",
                    "title": f"Check-in Today: {g_name}",
                    "message": f"Booking {b.booking_reference} arrives today at {b.check_in_time}.",
                    "severity": "info",
                    "entity_type": "booking",
                    "entity_id": b.id,
                    "is_read": False,
                    "created_at": now_iso,
                }
            )
        if b.check_out_date == today and b.status == "checked_in":
            alerts.append(
                {
                    "id": f"dyn-co-{b.id}",
                    "type": "today_checkout",
                    "title": f"Check-out Today: {g_name}",
                    "message": f"Booking {b.booking_reference} departs today by {b.check_out_time}.",
                    "severity": "info",
                    "entity_type": "booking",
                    "entity_id": b.id,
                    "is_read": False,
                    "created_at": now_iso,
                }
            )
        if b.status in {"confirmed", "checked_in", "checked_out"} and Decimal(str(b.outstanding_amount)) > 0:
            alerts.append(
                {
                    "id": f"dyn-pay-{b.id}",
                    "type": "pending_payment",
                    "title": f"Pending Payment: {b.booking_reference}",
                    "message": f"{g_name} has an outstanding balance of {b.outstanding_amount}.",
                    "severity": "warning",
                    "entity_type": "booking",
                    "entity_id": b.id,
                    "is_read": False,
                    "created_at": now_iso,
                }
            )
        if b.status == "confirmed" and today < b.check_in_date <= upcoming_end:
            alerts.append(
                {
                    "id": f"dyn-up-{b.id}",
                    "type": "upcoming_booking",
                    "title": f"Upcoming Stay: {g_name}",
                    "message": f"{b.booking_reference} checks in on {b.check_in_date.isoformat()}.",
                    "severity": "info",
                    "entity_type": "booking",
                    "entity_id": b.id,
                    "is_read": False,
                    "created_at": now_iso,
                }
            )
        if b.status == "cancelled" and b.cancelled_at and b.cancelled_at.date() >= today - timedelta(days=7):
            alerts.append(
                {
                    "id": f"dyn-can-{b.id}",
                    "type": "cancelled_booking",
                    "title": f"Cancelled Booking: {b.booking_reference}",
                    "message": f"{g_name}'s reservation was cancelled.",
                    "severity": "urgent",
                    "entity_type": "booking",
                    "entity_id": b.id,
                    "is_read": False,
                    "created_at": b.cancelled_at.isoformat(),
                }
            )

    cleaning_rooms = db.query(Room).filter(Room.deleted_at.is_(None), Room.status == "cleaning").all()
    for rm in cleaning_rooms:
        alerts.append(
            {
                "id": f"dyn-clean-{rm.id}",
                "type": "room_cleaning",
                "title": f"Cleaning Required: Room {rm.room_number}",
                "message": f"{rm.room_name} is marked as Cleaning.",
                "severity": "warning",
                "entity_type": "room",
                "entity_id": rm.id,
                "is_read": False,
                "created_at": now_iso,
            }
        )

    # Staff payments due check (batched aggregation for current month)
    month_start = today.replace(day=1)
    active_staff = db.query(Staff).filter(Staff.deleted_at.is_(None), Staff.employment_status == "active").all()
    if active_staff:
        units_by_staff = {
            sid: Decimal(str(total_u or 0))
            for sid, total_u in (
                db.query(StaffAttendance.staff_id, func.coalesce(func.sum(StaffAttendance.work_units), 0))
                .filter(StaffAttendance.attendance_date >= month_start)
                .group_by(StaffAttendance.staff_id)
                .all()
            )
        }
        paid_by_staff = {
            sid: Decimal(str(total_p or 0))
            for sid, total_p in (
                db.query(StaffPayment.staff_id, func.coalesce(func.sum(StaffPayment.amount_paid), 0))
                .filter(StaffPayment.period_end >= month_start)
                .group_by(StaffPayment.staff_id)
                .all()
            )
        }
        for s in active_staff:
            units = units_by_staff.get(s.id, Decimal("0"))
            paid_recent = paid_by_staff.get(s.id, Decimal("0"))
            earned = units * Decimal(str(s.daily_wage))
            if earned > paid_recent:
                alerts.append(
                    {
                        "id": f"dyn-staff-{s.id}",
                        "type": "staff_payment_due",
                        "title": f"Staff Wage Due: {s.full_name}",
                        "message": f"Earned {earned:.2f} this month with {paid_recent:.2f} paid so far.",
                        "severity": "warning",
                        "entity_type": "staff",
                        "entity_id": s.id,
                        "is_read": False,
                        "created_at": now_iso,
                    }
                )

    persisted = db.query(Notification).filter(Notification.is_read.is_(False)).order_by(Notification.created_at.desc()).limit(20).all()
    for n in persisted:
        alerts.append(
            {
                "id": n.id,
                "type": n.type,
                "title": n.title,
                "message": n.message,
                "severity": n.severity,
                "entity_type": n.entity_type,
                "entity_id": n.entity_id,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat(),
            }
        )

    return {"items": alerts, "unread_count": len(alerts)}


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if notification_id.startswith("dyn-"):
        return {"message": "Acknowledged."}
    notif = db.query(Notification).filter(Notification.id == notification_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found.")
    notif.is_read = True
    notif.read_at = datetime.now(timezone.utc)
    db.commit()
    return {"message": "Notification marked as read."}


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = 100,
    current_user: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [
        {
            "id": l.id,
            "user_id": l.user_id,
            "action": l.action,
            "entity_type": l.entity_type,
            "entity_id": l.entity_id,
            "old_values": l.old_values,
            "new_values": l.new_values,
            "ip_address": l.ip_address,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]
