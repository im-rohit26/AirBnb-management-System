from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import TimestampMixin, new_uuid


class Booking(Base, TimestampMixin):
    __tablename__ = "bookings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    booking_reference: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    property_id: Mapped[str] = mapped_column(String(36), ForeignKey("properties.id"), nullable=False)
    guest_id: Mapped[str] = mapped_column(String(36), ForeignKey("guests.id"), nullable=False, index=True)
    booking_source: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # airbnb, booking_com, other_ota, direct_phone, whatsapp, walk_in, other
    external_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    check_in_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    check_in_time: Mapped[str] = mapped_column(String(10), default="14:00", nullable=False)
    check_out_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    check_out_time: Mapped[str] = mapped_column(String(10), default="11:00", nullable=False)
    nights: Mapped[int] = mapped_column(Integer, nullable=False)
    adults: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    children: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    num_rooms: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="confirmed", nullable=False
    )  # inquiry, confirmed, checked_in, checked_out, cancelled, no_show
    price_per_night: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    accommodation_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    additional_charges: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    extra_guest_charges: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    cleaning_charges: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    amount_received: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    outstanding_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    payment_method: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    payment_status: Mapped[str] = mapped_column(
        String(30), default="unpaid", nullable=False
    )  # unpaid, partial, paid, refunded
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancellation_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    guest = relationship("Guest")
    property = relationship("Property")
    rooms: Mapped[List["BookingRoom"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan"
    )
    payments: Mapped[List["BookingPayment"]] = relationship(
        back_populates="booking", cascade="all, delete-orphan"
    )
    commission: Mapped[Optional["BookingCommission"]] = relationship(
        back_populates="booking", uselist=False, cascade="all, delete-orphan"
    )


class BookingRoom(Base, TimestampMixin):
    __tablename__ = "booking_rooms"
    __table_args__ = (UniqueConstraint("booking_id", "room_id", name="uq_booking_room"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False
    )
    room_id: Mapped[str] = mapped_column(String(36), ForeignKey("rooms.id"), nullable=False, index=True)
    nightly_rate: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    check_in_date: Mapped[date] = mapped_column(Date, nullable=False)
    check_out_date: Mapped[date] = mapped_column(Date, nullable=False)

    booking: Mapped["Booking"] = relationship(back_populates="rooms")
    room = relationship("Room")


class BookingPayment(Base, TimestampMixin):
    __tablename__ = "booking_payments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False)
    reference_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)

    booking: Mapped["Booking"] = relationship(back_populates="payments")


class BookingCommission(Base, TimestampMixin):
    __tablename__ = "booking_commissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    booking_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("bookings.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    is_applicable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    platform_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    commission_type: Mapped[str] = mapped_column(String(20), default="percentage", nullable=False)
    commission_rate: Mapped[Decimal] = mapped_column(Numeric(8, 2), default=Decimal("0.00"), nullable=False)
    calculated_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    final_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    is_overridden: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    net_amount_after_commission: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), nullable=False
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    booking: Mapped["Booking"] = relationship(back_populates="commission")
