from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import JSONType, TimestampMixin, new_uuid


class Property(Base, TimestampMixin):
    __tablename__ = "properties"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    contact_number: Mapped[str] = mapped_column(String(50), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="NAD", nullable=False)
    currency_symbol: Mapped[str] = mapped_column(String(10), default="N$", nullable=False)
    tax_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    registration_no: Mapped[Optional[str]] = mapped_column(String(100), default="16657091", nullable=True)
    website: Mapped[Optional[str]] = mapped_column(String(255), default="www.easystaynamibia.com", nullable=True)
    bank_name: Mapped[Optional[str]] = mapped_column(String(150), default="FNB Namibia", nullable=True)
    bank_account_name: Mapped[Optional[str]] = mapped_column(String(150), default="EasyStay Homes", nullable=True)
    bank_account_number: Mapped[Optional[str]] = mapped_column(String(100), default="64291630943", nullable=True)
    default_tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0.00"), nullable=False)
    logo_storage_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    settings: Mapped[Optional["PropertySettings"]] = relationship(
        back_populates="property", uselist=False, cascade="all, delete-orphan"
    )
    rooms: Mapped[List["Room"]] = relationship(back_populates="property", cascade="all, delete-orphan")


class PropertySettings(Base, TimestampMixin):
    __tablename__ = "property_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    property_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("properties.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    invoice_prefix: Mapped[str] = mapped_column(String(20), default="ESH", nullable=False)
    receipt_prefix: Mapped[str] = mapped_column(String(20), default="RCP", nullable=False)
    booking_prefix: Mapped[str] = mapped_column(String(20), default="BK", nullable=False)
    default_checkin_time: Mapped[str] = mapped_column(String(10), default="14:00", nullable=False)
    default_checkout_time: Mapped[str] = mapped_column(String(10), default="11:00", nullable=False)
    invoice_terms: Mapped[Optional[str]] = mapped_column(
        Text,
        default="Payment due upon check-in unless otherwise agreed.",
        nullable=True,
    )
    invoice_footer_note: Mapped[Optional[str]] = mapped_column(
        Text, default="We appreciate your booking.", nullable=True
    )
    paid_leave_days_per_month: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    session_inactivity_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    email_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    property: Mapped["Property"] = relationship(back_populates="settings")


class Room(Base, TimestampMixin):
    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("property_id", "room_number", name="uq_property_room_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    property_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("properties.id", ondelete="CASCADE"), nullable=False
    )
    room_number: Mapped[str] = mapped_column(String(50), nullable=False)
    room_name: Mapped[str] = mapped_column(String(150), nullable=False)
    room_type: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    max_occupancy: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    default_price_per_night: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    amenities: Mapped[Any] = mapped_column(JSONType, default=list, nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="available", nullable=False
    )  # available, occupied, cleaning, maintenance, out_of_service
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    property: Mapped["Property"] = relationship(back_populates="rooms")


class Guest(Base, TimestampMixin):
    __tablename__ = "guests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    phone: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    country: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    nationality: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    id_type: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    id_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
