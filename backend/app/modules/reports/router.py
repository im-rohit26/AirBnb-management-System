import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import and_, case, func
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import get_current_user, has_permission, require_permission
from app.models.auth import User
from app.models.booking import Booking, BookingCommission, BookingPayment, BookingRoom
from app.models.invoice import Invoice
from app.models.operations import Expense
from app.models.property import Property, Room
from app.models.staff import StaffPayment
from app.services.financial_service import DIRECT_SOURCES, money
from app.services.pdf_service import generate_report_pdf

router = APIRouter(tags=["Dashboard & Financial Reports"])

REVENUE_STATUSES = {"confirmed", "checked_in", "checked_out"}


def _resolve_date_range(
    period: str,
    date_from: Optional[date],
    date_to: Optional[date],
) -> Tuple[date, date]:
    today = date.today()
    if period == "today":
        return today, today
    if period == "week":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=6)
    if period == "month":
        start = today.replace(day=1)
        next_m = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, next_m - timedelta(days=1)
    if period == "year":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    if period == "custom" and date_from and date_to:
        return date_from, date_to
    return today.replace(day=1), today


@router.get("/dashboard/summary")
def dashboard_summary(
    period: str = Query(default="month"),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(require_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    start, end = _resolve_date_range(period, date_from, date_to)
    today = date.today()

    can_view_financials = (
        (current_user.role and current_user.role.name == "super_admin")
        or has_permission(current_user, "reports", "view")
    )

    prop_row = db.query(Property.currency_symbol).first()
    currency_symbol = prop_row[0] if prop_row else "$"

    room_counts = (
        db.query(Room.status, func.count(Room.id))
        .filter(Room.deleted_at.is_(None))
        .group_by(Room.status)
        .all()
    )
    total_rooms = sum(cnt for _, cnt in room_counts)
    available_rooms = sum(cnt for st, cnt in room_counts if st == "available")
    occupied_rooms = sum(cnt for st, cnt in room_counts if st == "occupied")

    ops_row = (
        db.query(
            func.coalesce(
                func.sum(
                    case(
                        (Booking.status == "checked_in", Booking.adults + Booking.children),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                Booking.check_in_date == today,
                                Booking.status.in_(["confirmed", "checked_in"]),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                Booking.check_out_date == today,
                                Booking.status.in_(["checked_in", "checked_out"]),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .filter(Booking.deleted_at.is_(None))
        .one()
    )
    active_guests = int(ops_row[0] or 0)
    todays_checkins = int(ops_row[1] or 0)
    todays_checkouts = int(ops_row[2] or 0)

    source_rows = (
        db.query(
            Booking.booking_source,
            func.count(Booking.id),
            func.coalesce(func.sum(Booking.total_amount), 0),
            func.coalesce(func.sum(func.coalesce(BookingCommission.final_amount, 0)), 0),
        )
        .outerjoin(BookingCommission, BookingCommission.booking_id == Booking.id)
        .filter(
            Booking.deleted_at.is_(None),
            Booking.status.in_(REVENUE_STATUSES),
            Booking.check_in_date >= start,
            Booking.check_in_date <= end,
        )
        .group_by(Booking.booking_source)
        .all()
    )

    total_period_bookings = 0
    gross_revenue = Decimal("0.00")
    total_commission = Decimal("0.00")
    source_distribution = []
    for src, cnt, rev_sum, comm_sum in source_rows:
        cnt_int = int(cnt or 0)
        rev_dec = Decimal(str(rev_sum or 0))
        comm_dec = Decimal(str(comm_sum or 0))
        total_period_bookings += cnt_int
        gross_revenue += rev_dec
        total_commission += comm_dec
        source_distribution.append(
            {
                "source": src.replace("_", " ").title(),
                "raw_source": src,
                "bookings": cnt_int,
                "revenue": float(money(rev_dec)),
            }
        )

    total_staff_payments = Decimal("0.00")
    net_revenue = Decimal("0.00")
    monthly_charts = []

    if can_view_financials:
        staff_sum = (
            db.query(func.coalesce(func.sum(StaffPayment.amount_paid), 0))
            .filter(StaffPayment.payment_date >= start, StaffPayment.payment_date <= end)
            .scalar()
        )
        total_staff_payments = Decimal(str(staff_sum or 0))

        expense_sum = (
            db.query(func.coalesce(func.sum(Expense.amount), 0))
            .filter(
                Expense.deleted_at.is_(None),
                Expense.expense_date >= start,
                Expense.expense_date <= end,
            )
            .scalar()
        )
        total_other_expenses = Decimal(str(expense_sum or 0))
        net_revenue = money(gross_revenue - total_commission - total_staff_payments - total_other_expenses)

        year_start = date(today.year, 1, 1)
        year_end = date(today.year, 12, 31)
        monthly_map: Dict[int, dict] = {
            m: {
                "month": date(today.year, m, 1).strftime("%b"),
                "revenue": Decimal("0.00"),
                "commission": Decimal("0.00"),
                "staff_cost": Decimal("0.00"),
                "bookings": 0,
                "nights_booked": 0,
            }
            for m in range(1, 13)
        }

        year_booking_rows = (
            db.query(
                Booking.check_in_date,
                Booking.total_amount,
                Booking.nights,
                Booking.num_rooms,
                BookingCommission.final_amount,
            )
            .outerjoin(BookingCommission, BookingCommission.booking_id == Booking.id)
            .filter(
                Booking.deleted_at.is_(None),
                Booking.status.in_(REVENUE_STATUSES),
                Booking.check_in_date >= year_start,
                Booking.check_in_date <= year_end,
            )
            .all()
        )
        for ci_date, tot_amt, nights, num_rooms, comm_amt in year_booking_rows:
            m = ci_date.month
            monthly_map[m]["revenue"] += Decimal(str(tot_amt or 0))
            monthly_map[m]["commission"] += Decimal(str(comm_amt or 0))
            monthly_map[m]["bookings"] += 1
            monthly_map[m]["nights_booked"] += int(nights or 0) * max(1, int(num_rooms or 1))

        year_staff_rows = (
            db.query(StaffPayment.payment_date, StaffPayment.amount_paid)
            .filter(StaffPayment.payment_date >= year_start, StaffPayment.payment_date <= year_end)
            .all()
        )
        for pay_date, amt_paid in year_staff_rows:
            monthly_map[pay_date.month]["staff_cost"] += Decimal(str(amt_paid or 0))

        total_rooms_count = max(1, total_rooms)
        for m in range(1, 13):
            entry = monthly_map[m]
            occ_rate = min(100.0, round((entry["nights_booked"] / (total_rooms_count * 30)) * 100, 1))
            monthly_charts.append(
                {
                    "month": entry["month"],
                    "revenue": float(money(entry["revenue"])),
                    "commission": float(money(entry["commission"])),
                    "staff_cost": float(money(entry["staff_cost"])),
                    "bookings": entry["bookings"],
                    "occupancy_rate": occ_rate,
                }
            )

    return {
        "period": period,
        "date_from": start.isoformat(),
        "date_to": end.isoformat(),
        "currency_symbol": currency_symbol,
        "can_view_financials": can_view_financials,
        "stats": {
            "total_bookings": total_period_bookings,
            "active_guests": active_guests,
            "todays_checkins": todays_checkins,
            "todays_checkouts": todays_checkouts,
            "available_rooms": available_rooms,
            "occupied_rooms": occupied_rooms,
            "total_rooms": total_rooms,
            "total_revenue": str(money(gross_revenue)) if can_view_financials else None,
            "total_platform_commission": str(money(total_commission)) if can_view_financials else None,
            "total_staff_payments": str(money(total_staff_payments)) if can_view_financials else None,
            "net_revenue": str(net_revenue) if can_view_financials else None,
        },
        "monthly_charts": monthly_charts,
        "source_distribution": source_distribution,
    }


@router.get("/bootstrap")
def bootstrap_app_data(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.modules.auth.router import _serialize_user
    from app.modules.notifications.router import list_notifications
    from app.modules.properties.router import list_properties

    user_data = _serialize_user(current_user)
    props_data = (
        list_properties(current_user=current_user, db=db)
        if (has_permission(current_user, "properties", "view") or has_permission(current_user, "rooms", "view"))
        else []
    )
    dash_data = (
        dashboard_summary(period="month", current_user=current_user, db=db)
        if has_permission(current_user, "dashboard", "view")
        else None
    )
    notif_data = list_notifications(current_user=current_user, db=db)
    return {
        "user": user_data,
        "properties": props_data,
        "dashboard": dash_data,
        "notifications": notif_data,
    }


def _build_report_data(
    db: Session,
    report_type: str,
    date_from: date,
    date_to: date,
) -> dict:
    bookings = (
        db.query(Booking)
        .options(
            joinedload(Booking.guest),
            joinedload(Booking.commission),
            joinedload(Booking.rooms).joinedload(BookingRoom.room),
        )
        .filter(
            Booking.deleted_at.is_(None),
            Booking.check_in_date >= date_from,
            Booking.check_in_date <= date_to,
        )
        .order_by(Booking.check_in_date.asc())
        .all()
    )
    valid_bookings = [b for b in bookings if b.status in REVENUE_STATUSES]

    payments = (
        db.query(BookingPayment)
        .filter(BookingPayment.payment_date >= date_from, BookingPayment.payment_date <= date_to)
        .all()
    )
    staff_payments = (
        db.query(StaffPayment)
        .options(joinedload(StaffPayment.staff))
        .filter(StaffPayment.payment_date >= date_from, StaffPayment.payment_date <= date_to)
        .all()
    )
    expenses = (
        db.query(Expense)
        .filter(Expense.deleted_at.is_(None), Expense.expense_date >= date_from, Expense.expense_date <= date_to)
        .all()
    )

    gross_booking_rev = sum((Decimal(str(b.total_amount)) for b in valid_bookings), Decimal("0.00"))
    platform_comm = sum(
        (Decimal(str(b.commission.final_amount)) if b.commission else Decimal("0.00") for b in valid_bookings),
        Decimal("0.00"),
    )
    direct_rev = sum(
        (Decimal(str(b.total_amount)) for b in valid_bookings if b.booking_source in DIRECT_SOURCES),
        Decimal("0.00"),
    )
    ota_rev = sum(
        (Decimal(str(b.total_amount)) for b in valid_bookings if b.booking_source not in DIRECT_SOURCES),
        Decimal("0.00"),
    )
    cash_collected = sum((Decimal(str(p.amount)) for p in payments), Decimal("0.00"))
    outstanding_guest = sum((Decimal(str(b.outstanding_amount)) for b in valid_bookings), Decimal("0.00"))
    staff_exp = sum((Decimal(str(p.amount_paid)) for p in staff_payments), Decimal("0.00"))
    other_exp = sum((Decimal(str(e.amount)) for e in expenses), Decimal("0.00"))
    net_booking_rev = money(gross_booking_rev - platform_comm)
    net_profit = money(net_booking_rev - staff_exp - other_exp)

    overview = {
        "gross_booking_revenue": str(money(gross_booking_rev)),
        "platform_commission": str(money(platform_comm)),
        "net_booking_revenue": str(net_booking_rev),
        "direct_booking_revenue": str(money(direct_rev)),
        "ota_booking_revenue": str(money(ota_rev)),
        "staff_expenses": str(money(staff_exp)),
        "additional_expenses": str(money(other_exp)),
        "total_collected_payments": str(money(cash_collected)),
        "outstanding_guest_payments": str(money(outstanding_guest)),
        "net_profit": str(net_profit),
    }

    columns: List[str] = []
    rows: List[List[str]] = []

    if report_type in {"daily_revenue", "weekly_revenue", "monthly_revenue", "yearly_revenue"}:
        buckets: Dict[str, dict] = defaultdict(
            lambda: {"bookings": 0, "gross": Decimal("0.00"), "comm": Decimal("0.00"), "collected": Decimal("0.00")}
        )
        for b in valid_bookings:
            if report_type == "daily_revenue":
                key = b.check_in_date.isoformat()
            elif report_type == "weekly_revenue":
                iso = b.check_in_date.isocalendar()
                key = f"{iso.year}-W{iso.week:02d}"
            elif report_type == "monthly_revenue":
                key = b.check_in_date.strftime("%Y-%m")
            else:
                key = str(b.check_in_date.year)
            buckets[key]["bookings"] += 1
            buckets[key]["gross"] += Decimal(str(b.total_amount))
            buckets[key]["comm"] += Decimal(str(b.commission.final_amount)) if b.commission else Decimal("0.00")
            buckets[key]["collected"] += Decimal(str(b.amount_received))

        columns = ["Period", "Bookings", "Gross Revenue", "Commission", "Net Revenue", "Cash Collected"]
        for k in sorted(buckets.keys()):
            v = buckets[k]
            net = money(v["gross"] - v["comm"])
            rows.append([k, str(v["bookings"]), str(money(v["gross"])), str(money(v["comm"])), str(net), str(money(v["collected"]))])

    elif report_type == "booking_source_performance":
        src_map: Dict[str, dict] = defaultdict(
            lambda: {"count": 0, "nights": 0, "gross": Decimal("0.00"), "comm": Decimal("0.00")}
        )
        for b in valid_bookings:
            src_map[b.booking_source]["count"] += 1
            src_map[b.booking_source]["nights"] += b.nights
            src_map[b.booking_source]["gross"] += Decimal(str(b.total_amount))
            src_map[b.booking_source]["comm"] += Decimal(str(b.commission.final_amount)) if b.commission else Decimal("0.00")
        columns = ["Booking Source", "Bookings", "Nights", "Gross Revenue", "Commission", "Net Revenue"]
        for s, v in src_map.items():
            rows.append([s.replace("_", " ").title(), str(v["count"]), str(v["nights"]), str(money(v["gross"])), str(money(v["comm"])), str(money(v["gross"] - v["comm"]))])

    elif report_type == "platform_commission":
        columns = ["Booking Ref", "Platform", "Check-in", "Gross Total", "Rate", "Commission", "Net After Comm"]
        for b in valid_bookings:
            if b.commission and b.commission.is_applicable:
                rows.append([
                    b.booking_reference,
                    b.commission.platform_name or b.booking_source,
                    b.check_in_date.isoformat(),
                    str(money(b.total_amount)),
                    f"{b.commission.commission_rate} ({b.commission.commission_type})",
                    str(money(b.commission.final_amount)),
                    str(money(b.commission.net_amount_after_commission)),
                ])

    elif report_type == "room_occupancy":
        rooms = db.query(Room).filter(Room.deleted_at.is_(None)).order_by(Room.room_number.asc()).all()
        total_days = max(1, (date_to - date_from).days + 1)
        columns = ["Room", "Type", "Bookings", "Nights Occupied", "Occupancy %", "Accommodation Rev"]
        for rm in rooms:
            rm_bookings = [
                b for b in valid_bookings if any(br.room_id == rm.id for br in b.rooms)
            ]
            nights = sum(b.nights for b in rm_bookings)
            rev = sum((Decimal(str(b.accommodation_amount)) for b in rm_bookings), Decimal("0.00"))
            occ = min(100.0, round((nights / total_days) * 100, 1))
            rows.append([f"{rm.room_number} - {rm.room_name}", rm.room_type, str(len(rm_bookings)), str(nights), f"{occ}%", str(money(rev))])

    elif report_type == "staff_salary":
        columns = ["Payment Ref", "Employee", "Period", "Days Worked", "Gross Salary", "Amount Paid", "Remaining"]
        for sp in staff_payments:
            rows.append([
                sp.payment_reference,
                sp.staff.full_name if sp.staff else "",
                f"{sp.period_start} to {sp.period_end}",
                str(sp.days_worked),
                str(money(sp.gross_salary)),
                str(money(sp.amount_paid)),
                str(money(sp.remaining_balance)),
            ])

    elif report_type == "outstanding_payments":
        columns = ["Booking Ref", "Guest", "Source", "Check-in", "Total Amount", "Paid", "Outstanding"]
        for b in valid_bookings:
            if Decimal(str(b.outstanding_amount)) > 0:
                rows.append([
                    b.booking_reference,
                    b.guest.full_name if b.guest else "",
                    b.booking_source.replace("_", " ").title(),
                    b.check_in_date.isoformat(),
                    str(money(b.total_amount)),
                    str(money(b.amount_received)),
                    str(money(b.outstanding_amount)),
                ])

    elif report_type == "invoices":
        invs = (
            db.query(Invoice)
            .filter(Invoice.issue_date >= date_from, Invoice.issue_date <= date_to)
            .order_by(Invoice.issue_date.desc())
            .all()
        )
        columns = ["Invoice #", "Issue Date", "Guest", "Status", "Payment Status", "Total", "Paid", "Balance"]
        for i in invs:
            rows.append([
                i.invoice_number,
                i.issue_date.isoformat(),
                (i.guest_snapshot or {}).get("full_name", ""),
                i.status,
                i.payment_status,
                str(money(i.total_amount)),
                str(money(i.amount_paid)),
                str(money(i.outstanding_balance)),
            ])
    else:
        raise HTTPException(status_code=400, detail="Unsupported report type.")

    return {
        "report_type": report_type,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "overview": overview,
        "columns": columns,
        "rows": rows,
    }


@router.get("/reports/{report_type}")
def get_financial_report(
    report_type: str,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(require_permission("reports", "view")),
    db: Session = Depends(get_db),
):
    start, end = _resolve_date_range("custom" if (date_from and date_to) else "month", date_from, date_to)
    return _build_report_data(db, report_type, start, end)


@router.get("/reports/{report_type}/export")
def export_financial_report(
    report_type: str,
    format: str = Query(default="csv"),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(require_permission("reports", "export")),
    db: Session = Depends(get_db),
):
    start, end = _resolve_date_range("custom" if (date_from and date_to) else "month", date_from, date_to)
    data = _build_report_data(db, report_type, start, end)

    if format == "csv":
        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(data["columns"])
        writer.writerows(data["rows"])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{report_type}_{start}_{end}.csv"'},
        )

    if format == "pdf":
        title = report_type.replace("_", " ").title() + " Report"
        subtitle = f"Period: {start.isoformat()} to {end.isoformat()}"
        pdf_bytes = generate_report_pdf(title, subtitle, data["columns"], data["rows"])
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{report_type}_{start}_{end}.pdf"'},
        )

    raise HTTPException(status_code=400, detail="Format must be csv or pdf.")
