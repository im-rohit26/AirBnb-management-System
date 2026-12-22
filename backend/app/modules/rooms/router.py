from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models.auth import User
from app.models.booking import Booking, BookingRoom
from app.models.property import Property, Room
from app.services.audit_service import record_audit

router = APIRouter(prefix="/rooms", tags=["Rooms"])

VALID_ROOM_STATUSES = {"available", "occupied", "cleaning", "maintenance", "out_of_service"}
ACTIVE_BOOKING_STATUSES = {"inquiry", "confirmed", "checked_in"}


class RoomCreateUpdate(BaseModel):
    property_id: str
    room_number: str = Field(min_length=1, max_length=50)
    room_name: str = Field(min_length=1, max_length=150)
    room_type: str = Field(min_length=1, max_length=100)
    description: Optional[str] = None
    max_occupancy: int = Field(default=2, ge=1, le=30)
    default_price_per_night: Decimal = Field(ge=0)
    amenities: List[str] = []
    status: str = "available"


class RoomStatusUpdate(BaseModel):
    status: str


def _serialize_room(r: Room) -> dict:
    return {
        "id": r.id,
        "property_id": r.property_id,
        "room_number": r.room_number,
        "room_name": r.room_name,
        "room_type": r.room_type,
        "description": r.description,
        "max_occupancy": r.max_occupancy,
        "default_price_per_night": str(r.default_price_per_night),
        "amenities": r.amenities or [],
        "status": r.status,
    }


def get_overlapping_room_ids(
    db: Session,
    check_in_date: date,
    check_out_date: date,
    exclude_booking_id: Optional[str] = None,
) -> set[str]:
    query = (
        db.query(BookingRoom.room_id)
        .join(Booking, Booking.id == BookingRoom.booking_id)
        .filter(
            Booking.deleted_at.is_(None),
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
            BookingRoom.check_in_date < check_out_date,
            BookingRoom.check_out_date > check_in_date,
        )
    )
    if exclude_booking_id:
        query = query.filter(Booking.id != exclude_booking_id)
    return {row[0] for row in query.all()}


@router.get("")
def list_rooms(
    property_id: Optional[str] = None,
    status: Optional[str] = None,
    current_user: User = Depends(require_permission("rooms", "view")),
    db: Session = Depends(get_db),
):
    q = db.query(Room).filter(Room.deleted_at.is_(None))
    if property_id:
        q = q.filter(Room.property_id == property_id)
    if status:
        q = q.filter(Room.status == status)
    rooms = q.order_by(Room.room_number.asc()).all()
    return [_serialize_room(r) for r in rooms]


@router.get("/availability")
def check_room_availability(
    check_in_date: date = Query(...),
    check_out_date: date = Query(...),
    property_id: Optional[str] = None,
    exclude_booking_id: Optional[str] = None,
    current_user: User = Depends(require_permission("rooms", "view")),
    db: Session = Depends(get_db),
):
    if check_out_date <= check_in_date:
        raise HTTPException(status_code=422, detail="Check-out date must be after check-in date.")

    q = db.query(Room).filter(Room.deleted_at.is_(None))
    if property_id:
        q = q.filter(Room.property_id == property_id)
    rooms = q.order_by(Room.room_number.asc()).all()
    booked_ids = get_overlapping_room_ids(db, check_in_date, check_out_date, exclude_booking_id)

    results = []
    for r in rooms:
        item = _serialize_room(r)
        is_blocked_by_status = r.status in {"maintenance", "out_of_service"}
        is_booked = r.id in booked_ids
        item["is_available"] = (not is_booked) and (not is_blocked_by_status)
        item["unavailable_reason"] = (
            "Overlapping booking"
            if is_booked
            else (f"Room is {r.status.replace('_', ' ')}" if is_blocked_by_status else None)
        )
        results.append(item)
    return results


@router.post("", status_code=201)
def create_room(
    payload: RoomCreateUpdate,
    current_user: User = Depends(require_permission("rooms", "create")),
    db: Session = Depends(get_db),
):
    if payload.status not in VALID_ROOM_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid room status.")
    if not db.query(Property).filter(Property.id == payload.property_id).first():
        raise HTTPException(status_code=404, detail="Property not found.")
    dup = (
        db.query(Room)
        .filter(
            Room.property_id == payload.property_id,
            Room.room_number == payload.room_number.strip(),
            Room.deleted_at.is_(None),
        )
        .first()
    )
    if dup:
        raise HTTPException(status_code=409, detail="Room number already exists for this property.")

    room = Room(**payload.model_dump())
    db.add(room)
    record_audit(db, current_user.id, "CREATE_ROOM", "room", room.id, new_values={"room_number": room.room_number})
    db.commit()
    db.refresh(room)
    return _serialize_room(room)


@router.patch("/{room_id}")
def update_room(
    room_id: str,
    payload: RoomCreateUpdate,
    current_user: User = Depends(require_permission("rooms", "edit")),
    db: Session = Depends(get_db),
):
    if payload.status not in VALID_ROOM_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid room status.")
    room = db.query(Room).filter(Room.id == room_id, Room.deleted_at.is_(None)).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found.")

    for k, v in payload.model_dump().items():
        setattr(room, k, v)
    record_audit(db, current_user.id, "UPDATE_ROOM", "room", room.id, new_values={"room_number": room.room_number, "status": room.status})
    db.commit()
    db.refresh(room)
    return _serialize_room(room)


@router.patch("/{room_id}/status")
def update_room_status(
    room_id: str,
    payload: RoomStatusUpdate,
    current_user: User = Depends(require_permission("rooms", "edit")),
    db: Session = Depends(get_db),
):
    if payload.status not in VALID_ROOM_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid room status.")
    room = db.query(Room).filter(Room.id == room_id, Room.deleted_at.is_(None)).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found.")

    old_st = room.status
    room.status = payload.status
    record_audit(db, current_user.id, "UPDATE_ROOM_STATUS", "room", room.id, old_values={"status": old_st}, new_values={"status": room.status})
    db.commit()
    db.refresh(room)
    return _serialize_room(room)


@router.delete("/{room_id}")
def delete_room(
    room_id: str,
    current_user: User = Depends(require_permission("rooms", "delete")),
    db: Session = Depends(get_db),
):
    room = db.query(Room).filter(Room.id == room_id, Room.deleted_at.is_(None)).first()
    if not room:
        raise HTTPException(status_code=404, detail="Room not found.")
    has_active_booking = (
        db.query(BookingRoom.id)
        .join(Booking, Booking.id == BookingRoom.booking_id)
        .filter(
            BookingRoom.room_id == room_id,
            Booking.deleted_at.is_(None),
            Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        )
        .first()
    )
    if has_active_booking:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete room with active or upcoming bookings. Cancel or reassign those bookings first.",
        )
    room.deleted_at = datetime.now(timezone.utc)
    record_audit(db, current_user.id, "DELETE_ROOM", "room", room.id)
    db.commit()
    return {"message": "Room deleted."}
