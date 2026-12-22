from datetime import date, datetime
from decimal import Decimal
from typing import Any, List, Optional
from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import JSONType, TimestampMixin, new_uuid, utcnow


class Staff(Base, TimestampMixin):
    __tablename__ = "staff"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    property_id: Mapped[str] = mapped_column(String(36), ForeignKey("properties.id"), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(60), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    job_role: Mapped[str] = mapped_column(String(60), nullable=False)
    joining_date: Mapped[date] = mapped_column(Date, nullable=False)
    employment_status: Mapped[str] = mapped_column(String(30), default="active", nullable=False)
    daily_wage: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_preference: Mapped[str] = mapped_column(String(30), default="monthly", nullable=False)
    bank_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    emergency_contact: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    attendance_records: Mapped[List["StaffAttendance"]] = relationship(
        back_populates="staff", cascade="all, delete-orphan"
    )
    payments: Mapped[List["StaffPayment"]] = relationship(back_populates="staff")


class StaffAttendance(Base, TimestampMixin):
    __tablename__ = "staff_attendance"
    __table_args__ = (UniqueConstraint("staff_id", "attendance_date", name="uq_staff_attendance_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    staff_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("staff.id", ondelete="CASCADE"), nullable=False
    )
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # present, half_day, absent, paid_leave
    work_units: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)

    staff: Mapped["Staff"] = relationship(back_populates="attendance_records")


class StaffPayment(Base, TimestampMixin):
    __tablename__ = "staff_payments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    payment_reference: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    staff_id: Mapped[str] = mapped_column(String(36), ForeignKey("staff.id"), nullable=False, index=True)
    property_id: Mapped[str] = mapped_column(String(36), ForeignKey("properties.id"), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    days_worked: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    daily_wage_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    gross_salary: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    previous_outstanding: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    advance_deducted: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    advance_paid: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    remaining_balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False)
    transaction_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), unique=True, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)

    staff: Mapped["Staff"] = relationship(back_populates="payments")
    receipt: Mapped[Optional["StaffPaymentReceipt"]] = relationship(
        back_populates="staff_payment", uselist=False, cascade="all, delete-orphan"
    )


class StaffPaymentReceipt(Base):
    __tablename__ = "staff_payment_receipts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    receipt_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    staff_payment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("staff_payments.id"), unique=True, nullable=False
    )
    staff_id: Mapped[str] = mapped_column(String(36), ForeignKey("staff.id"), nullable=False)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    pdf_storage_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snapshot: Mapped[Any] = mapped_column(JSONType, nullable=False)
    generated_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    staff_payment: Mapped["StaffPayment"] = relationship(back_populates="receipt")
