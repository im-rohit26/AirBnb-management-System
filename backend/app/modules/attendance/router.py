from datetime import date
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import require_permission
from app.models.auth import User
from app.models.operations import AuditLog
from app.models.staff import Staff, StaffAttendance
from app.services.audit_service import record_audit

router = APIRouter(prefix="/attendance", tags=["Staff Attendance"])

WORK_UNIT_MAP = {
    "present": Decimal("1.00"),
    "half_day": Decimal("0.50"),
    "absent": Decimal("0.00"),
    "paid_leave": Decimal("1.00"),
}


class AttendanceUpsertRequest(BaseModel):
    staff_id: str
    attendance_date: date
    status: str  # present, half_day, absent, paid_leave
    notes: Optional[str] = None


class BulkAttendanceRequest(BaseModel):
    records: List[AttendanceUpsertRequest]


def _serialize_att(a: StaffAttendance) -> dict:
    return {
        "id": a.id,
        "staff_id": a.staff_id,
        "staff_name": a.staff.full_name if a.staff else "",
        "job_role": a.staff.job_role if a.staff else "",
        "daily_wage": str(a.staff.daily_wage) if a.staff else "0.00",
        "attendance_date": a.attendance_date.isoformat(),
        "status": a.status,
        "work_units": str(a.work_units),
        "notes": a.notes,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }


@router.get("")
def list_attendance(
    staff_id: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    current_user: User = Depends(require_permission("attendance", "view")),
    db: Session = Depends(get_db),
):
    q = db.query(StaffAttendance).options(joinedload(StaffAttendance.staff))
    if staff_id:
        q = q.filter(StaffAttendance.staff_id == staff_id)
    if date_from:
        q = q.filter(StaffAttendance.attendance_date >= date_from)
    if date_to:
        q = q.filter(StaffAttendance.attendance_date <= date_to)
    records = q.order_by(StaffAttendance.attendance_date.desc()).all()
    return [_serialize_att(r) for r in records]


@router.post("", status_code=201)
def mark_attendance(
    payload: AttendanceUpsertRequest,
    current_user: User = Depends(require_permission("attendance", "create")),
    db: Session = Depends(get_db),
):
    if payload.status not in WORK_UNIT_MAP:
        raise HTTPException(status_code=400, detail="Status must be present, half_day, absent, or paid_leave.")

    staff_member = db.query(Staff).filter(Staff.id == payload.staff_id, Staff.deleted_at.is_(None)).first()
    if not staff_member:
        raise HTTPException(status_code=404, detail="Staff member not found.")

    work_units = WORK_UNIT_MAP[payload.status]
    existing = (
        db.query(StaffAttendance)
        .filter(
            StaffAttendance.staff_id == payload.staff_id,
            StaffAttendance.attendance_date == payload.attendance_date,
        )
        .first()
    )
    if existing:
        old_vals = {"status": existing.status, "work_units": existing.work_units, "notes": existing.notes}
        existing.status = payload.status
        existing.work_units = work_units
        existing.notes = payload.notes
        existing.updated_by = current_user.id
        record_audit(
            db,
            current_user.id,
            "EDIT_ATTENDANCE",
            "staff_attendance",
            existing.id,
            old_values=old_vals,
            new_values={"status": payload.status, "work_units": work_units, "date": payload.attendance_date},
        )
        db.commit()
        db.refresh(existing)
        return _serialize_att(existing)

    rec = StaffAttendance(
        staff_id=payload.staff_id,
        attendance_date=payload.attendance_date,
        status=payload.status,
        work_units=work_units,
        notes=payload.notes,
        recorded_by=current_user.id,
        updated_by=current_user.id,
    )
    db.add(rec)
    db.flush()
    record_audit(
        db,
        current_user.id,
        "MARK_ATTENDANCE",
        "staff_attendance",
        rec.id,
        new_values={"staff_id": payload.staff_id, "status": payload.status, "date": payload.attendance_date},
    )
    db.commit()
    db.refresh(rec)
    return _serialize_att(rec)


@router.get("/summary")
def attendance_summary(
    date_from: date = Query(...),
    date_to: date = Query(...),
    staff_id: Optional[str] = None,
    current_user: User = Depends(require_permission("attendance", "view")),
    db: Session = Depends(get_db),
):
    q = db.query(Staff).filter(Staff.deleted_at.is_(None))
    if staff_id:
        q = q.filter(Staff.id == staff_id)
    members = q.order_by(Staff.full_name.asc()).all()

    results = []
    for m in members:
        recs = (
            db.query(StaffAttendance)
            .filter(
                StaffAttendance.staff_id == m.id,
                StaffAttendance.attendance_date >= date_from,
                StaffAttendance.attendance_date <= date_to,
            )
            .all()
        )
        total_units = sum((Decimal(str(r.work_units)) for r in recs), Decimal("0.00"))
        present_days = sum(1 for r in recs if r.status == "present")
        half_days = sum(1 for r in recs if r.status == "half_day")
        absent_days = sum(1 for r in recs if r.status == "absent")
        paid_leave_days = sum(1 for r in recs if r.status == "paid_leave")
        earned_wage = (total_units * Decimal(str(m.daily_wage))).quantize(Decimal("0.01"))
        results.append(
            {
                "staff_id": m.id,
                "full_name": m.full_name,
                "job_role": m.job_role,
                "daily_wage": str(m.daily_wage),
                "total_work_units": str(total_units.quantize(Decimal("0.01"))),
                "present_days": present_days,
                "half_days": half_days,
                "absent_days": absent_days,
                "paid_leave_days": paid_leave_days,
                "earned_salary": str(earned_wage),
            }
        )
    return results


@router.get("/{attendance_id}/audit")
def get_attendance_audit(
    attendance_id: str,
    current_user: User = Depends(require_permission("attendance", "view")),
    db: Session = Depends(get_db),
):
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.entity_type == "staff_attendance", AuditLog.entity_id == attendance_id)
        .order_by(AuditLog.created_at.desc())
        .all()
    )
    return [
        {
            "id": l.id,
            "action": l.action,
            "old_values": l.old_values,
            "new_values": l.new_values,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


@router.delete("/{attendance_id}")
def delete_attendance(
    attendance_id: str,
    current_user: User = Depends(require_permission("attendance", "delete")),
    db: Session = Depends(get_db),
):
    rec = db.query(StaffAttendance).filter(StaffAttendance.id == attendance_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail="Attendance record not found.")
    record_audit(
        db,
        current_user.id,
        "DELETE_ATTENDANCE",
        "staff_attendance",
        rec.id,
        old_values={
            "staff_id": rec.staff_id,
            "date": rec.attendance_date,
            "status": rec.status,
            "work_units": rec.work_units,
        },
    )
    db.delete(rec)
    db.commit()
    return {"message": "Attendance record deleted."}
