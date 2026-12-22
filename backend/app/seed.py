from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.auth import User, UserPermission, UserRole
from app.models.booking import Booking, BookingCommission, BookingPayment, BookingRoom
from app.models.invoice import DocumentSequence
from app.models.operations import Expense, Notification
from app.models.property import Guest, Property, PropertySettings, Room
from app.models.staff import Staff, StaffAttendance, StaffPayment
from app.modules.users.router import ALL_MODULES
from app.services.security import hash_password


def _sync_booking_sequences(db: Session) -> None:
    """Ensure document_sequences stays aligned with existing booking references."""
    refs = db.query(Booking.booking_reference).all()
    max_by_key: dict[str, int] = {}
    for (ref,) in refs:
        if not ref or "-" not in ref:
            continue
        parts = ref.rsplit("-", 1)
        if len(parts) == 2 and parts[1].isdigit():
            key, num = parts[0], int(parts[1])
            if num > max_by_key.get(key, 0):
                max_by_key[key] = num

    for key, max_num in max_by_key.items():
        seq = db.query(DocumentSequence).filter(DocumentSequence.doc_key == key).first()
        if not seq:
            db.add(DocumentSequence(doc_key=key, last_number=max_num))
        elif seq.last_number < max_num:
            seq.last_number = max_num
    db.flush()


def ensure_system_roles(db: Session) -> dict[str, UserRole]:
    roles = {}
    for name, display, desc in [
        ("super_admin", "Super Admin / Owner", "Full access to all modules, finances, and settings"),
        ("staff_admin", "Admin / Staff User", "Configurable module-based access assigned by the owner"),
    ]:
        role = db.query(UserRole).filter(UserRole.name == name).first()
        if not role:
            role = UserRole(name=name, display_name=display, description=desc, is_system=True)
            db.add(role)
            db.flush()
        roles[name] = role
    return roles


def _apply_easystay_branding(db: Session) -> None:
    """Upgrade old initial placeholder property branding to EasyStay Namibia if still unchanged."""
    legacy = db.query(Property).filter(Property.name == "Harborview Boutique Suites").first()
    if legacy:
        legacy.name = "EasyStay Namibia"
        legacy.address = "1366 Ombika Street, Wild Olive Complex, 2nd Floor, Unit 93"
        legacy.country = "Namibia"
        legacy.city = "Windhoek"
        legacy.contact_number = "+264 81 723 9999"
        legacy.email = "bookings@easystaynamibia.com"
        legacy.currency = "NAD"
        legacy.currency_symbol = "N$"
        legacy.registration_no = "16657091"
        legacy.website = "www.easystaynamibia.com"
        legacy.bank_name = "FNB Namibia"
        legacy.bank_account_name = "EasyStay Homes"
        legacy.bank_account_number = "64291630943"
        legacy.timezone = "Africa/Windhoek"
        if legacy.settings:
            legacy.settings.invoice_prefix = "ESH"
            legacy.settings.invoice_terms = "Payment due upon check-in unless otherwise agreed."
            legacy.settings.invoice_footer_note = "We appreciate your booking."
        db.flush()


def seed_initial_data(db: Session) -> None:
    settings = get_settings()
    roles = ensure_system_roles(db)

    # Always ensure an owner account exists on fresh install
    owner = db.query(User).filter(User.email == "owner@hostledger.com").first()
    if not owner:
        owner = User(
            role_id=roles["super_admin"].id,
            full_name="Property Owner",
            email="owner@hostledger.com",
            password_hash=hash_password("Owner@12345"),
            phone="+264 81 723 9999",
            is_active=True,
            is_first_login=False,
            email_verified_at=datetime.now(timezone.utc),
        )
        db.add(owner)
        db.flush()

    if not settings.SEED_DEMO_DATA:
        _apply_easystay_branding(db)
        _sync_booking_sequences(db)
        db.commit()
        return

    # Only seed demo records if no properties exist yet
    if db.query(Property).count() > 0:
        _apply_easystay_branding(db)
        _sync_booking_sequences(db)
        db.commit()
        return

    # Demo Staff Admin User (with restricted financial access)
    staff_user = User(
        role_id=roles["staff_admin"].id,
        full_name="Maya Frontdesk",
        email="staff@hostledger.com",
        password_hash=hash_password("Staff@12345"),
        phone="+1 555-0102",
        is_active=True,
        is_first_login=True,
    )
    db.add(staff_user)
    db.flush()
    for mod in ALL_MODULES:
        is_ops = mod in {"dashboard", "bookings", "calendar", "guests", "rooms", "attendance"}
        db.add(
            UserPermission(
                user_id=staff_user.id,
                module=mod,
                can_view=is_ops,
                can_create=mod in {"bookings", "guests", "attendance"},
                can_edit=mod in {"bookings", "guests", "rooms", "attendance"},
                can_delete=False,
                can_export=False,
            )
        )

    # Demo Property (EasyStay Namibia)
    prop = Property(
        name="EasyStay Namibia",
        address="1366 Ombika Street, Wild Olive Complex, 2nd Floor, Unit 93",
        country="Namibia",
        city="Windhoek",
        contact_number="+264 81 723 9999",
        email="bookings@easystaynamibia.com",
        currency="NAD",
        currency_symbol="N$",
        tax_id=None,
        registration_no="16657091",
        website="www.easystaynamibia.com",
        bank_name="FNB Namibia",
        bank_account_name="EasyStay Homes",
        bank_account_number="64291630943",
        default_tax_rate=Decimal("0.00"),
        timezone="Africa/Windhoek",
        is_active=True,
    )
    db.add(prop)
    db.flush()

    prop_settings = PropertySettings(
        property_id=prop.id,
        invoice_prefix="ESH",
        receipt_prefix="RCP",
        booking_prefix="BK",
        default_checkin_time="14:00",
        default_checkout_time="10:00",
        invoice_terms="Payment due upon check-in unless otherwise agreed.",
        invoice_footer_note="We appreciate your booking.",
    )
    db.add(prop_settings)

    # Rooms
    rooms_data = [
        ("101", "Ocean Breeze Studio", "Studio Suite", 2, Decimal("145.00"), "occupied", ["Wi-Fi", "Ocean View", "Queen Bed", "Kitchenette", "AC"]),
        ("102", "Palm Courtyard Room", "Deluxe Room", 2, Decimal("120.00"), "available", ["Wi-Fi", "Patio", "Smart TV", "Coffee Maker"]),
        ("201", "Sunset Horizon Loft", "Executive Loft", 4, Decimal("210.00"), "occupied", ["Wi-Fi", "Balcony", "King Bed", "Full Kitchen", "Washer"]),
        ("202", "Garden Terrace Suite", "Junior Suite", 3, Decimal("165.00"), "cleaning", ["Wi-Fi", "Garden View", "AC", "Workspace"]),
        ("301", "Penthouse Sky Villa", "Penthouse", 6, Decimal("320.00"), "available", ["Wi-Fi", "Panoramic View", "2 Bedrooms", "Hot Tub", "Parking"]),
        ("302", "Cozy Harbor Cabin", "Standard Room", 2, Decimal("95.00"), "maintenance", ["Wi-Fi", "AC", "Workspace"]),
    ]
    room_objs = []
    for num, name, rtype, occ, price, st, am in rooms_data:
        r = Room(
            property_id=prop.id,
            room_number=num,
            room_name=name,
            room_type=rtype,
            description=f"{rtype} with curated coastal amenities.",
            max_occupancy=occ,
            default_price_per_night=price,
            amenities=am,
            status=st,
        )
        db.add(r)
        room_objs.append(r)
    db.flush()

    # Guests
    guests_data = [
        ("Elena Rostova", "elena.rostova@example.com", "+1 415-555-0141", "United States", "American", "Passport", "P9920144"),
        ("Marcus Vance", "marcus.vance@example.com", "+44 7700 900412", "United Kingdom", "British", "Passport", "UK441209"),
        ("Priya Nair", "priya.nair@example.com", "+1 212-555-0193", "Canada", "Canadian", "Driver License", "DL-88321"),
        ("Lucas Meyer", "lucas.meyer@example.com", "+49 170 5550192", "Germany", "German", "Passport", "DE771902"),
    ]
    guest_objs = []
    for name, email, phone, country, nat, id_t, id_n in guests_data:
        g = Guest(
            full_name=name,
            email=email,
            phone=phone,
            country=country,
            nationality=nat,
            id_type=id_t,
            id_number=id_n,
            address=f"{country}",
        )
        db.add(g)
        guest_objs.append(g)
    db.flush()

    today = date.today()
    # Bookings (diverse sources & statuses)
    demo_bookings = [
        (
            "BK-2026-0001", guest_objs[0], room_objs[0], "airbnb", "AB-993812",
            today - timedelta(days=2), today + timedelta(days=2), "checked_in",
            Decimal("145.00"), Decimal("25.00"), Decimal("0.00"), Decimal("58.00"), Decimal("663.00"), Decimal("663.00"),
            "ota_payout", "paid", True, "Airbnb", "percentage", Decimal("15.00"), Decimal("99.45"),
        ),
        (
            "BK-2026-0002", guest_objs[1], room_objs[2], "booking_com", "BDC-441029",
            today, today + timedelta(days=3), "confirmed",
            Decimal("210.00"), Decimal("40.00"), Decimal("30.00"), Decimal("64.00"), Decimal("704.00"), Decimal("350.00"),
            "card", "partial", True, "Booking.com", "percentage", Decimal("18.00"), Decimal("126.72"),
        ),
        (
            "BK-2026-0003", guest_objs[2], room_objs[4], "direct_phone", None,
            today + timedelta(days=2), today + timedelta(days=5), "confirmed",
            Decimal("320.00"), Decimal("0.00"), Decimal("50.00"), Decimal("91.00"), Decimal("1001.00"), Decimal("500.00"),
            "bank_transfer", "partial", False, "Direct", "percentage", Decimal("0.00"), Decimal("0.00"),
        ),
        (
            "BK-2026-0004", guest_objs[3], room_objs[1], "whatsapp", None,
            today - timedelta(days=7), today - timedelta(days=4), "checked_out",
            Decimal("120.00"), Decimal("0.00"), Decimal("0.00"), Decimal("36.00"), Decimal("396.00"), Decimal("396.00"),
            "cash", "paid", False, "Direct", "percentage", Decimal("0.00"), Decimal("0.00"),
        ),
    ]
    for (
        ref, g, rm, src, ext, ci, co, st, rate, clean, disc, tax, tot, rec, pm, ps,
        c_app, p_name, c_type, c_rate, c_amt
    ) in demo_bookings:
        nights = (co - ci).days
        accom = rate * nights
        out = max(Decimal("0.00"), tot - rec)
        bk = Booking(
            booking_reference=ref,
            property_id=prop.id,
            guest_id=g.id,
            booking_source=src,
            external_reference=ext,
            check_in_date=ci,
            check_in_time="15:00",
            check_out_date=co,
            check_out_time="11:00",
            nights=nights,
            adults=2,
            children=0,
            num_rooms=1,
            status=st,
            price_per_night=rate,
            accommodation_amount=accom,
            cleaning_charges=clean,
            discount_amount=disc,
            tax_amount=tax,
            total_amount=tot,
            amount_received=rec,
            outstanding_amount=out,
            payment_method=pm,
            payment_status=ps,
            created_by=owner.id,
        )
        db.add(bk)
        db.flush()
        db.add(BookingRoom(booking_id=bk.id, room_id=rm.id, nightly_rate=rate, check_in_date=ci, check_out_date=co))
        if rec > 0:
            db.add(BookingPayment(booking_id=bk.id, amount=rec, payment_date=ci, payment_method=pm, reference_number=ext or ref, recorded_by=owner.id))
        db.add(
            BookingCommission(
                booking_id=bk.id,
                is_applicable=c_app,
                platform_name=p_name,
                commission_type=c_type,
                commission_rate=c_rate,
                calculated_amount=c_amt,
                final_amount=c_amt,
                is_overridden=False,
                net_amount_after_commission=tot - c_amt,
            )
        )

    # Demo Staff & Attendance
    staff_members = [
        ("Rosa Delgado", "+1 619-555-0211", "housekeeper", Decimal("28.00"), "weekly"),
        ("David Chen", "+1 619-555-0212", "maintenance", Decimal("35.00"), "monthly"),
        ("Sofia Morales", "+1 619-555-0213", "receptionist", Decimal("32.00"), "monthly"),
    ]
    staff_objs = []
    for name, phone, role_s, wage, pref in staff_members:
        s = Staff(
            property_id=prop.id,
            full_name=name,
            phone=phone,
            job_role=role_s,
            joining_date=today - timedelta(days=120),
            employment_status="active",
            daily_wage=wage,
            payment_preference=pref,
        )
        db.add(s)
        staff_objs.append(s)
    db.flush()

    for d_off in range(1, 10):
        att_date = today - timedelta(days=d_off)
        for idx, s in enumerate(staff_objs):
            st_val = "half_day" if (d_off == 3 and idx == 0) else "present"
            units = Decimal("0.50") if st_val == "half_day" else Decimal("1.00")
            db.add(
                StaffAttendance(
                    staff_id=s.id,
                    attendance_date=att_date,
                    status=st_val,
                    work_units=units,
                    recorded_by=owner.id,
                )
            )

    # Sample Expense & Notification
    db.add(
        Expense(
            property_id=prop.id,
            category="supplies",
            description="Organic linen & bath amenity restock",
            amount=Decimal("185.00"),
            expense_date=today - timedelta(days=3),
            payment_method="card",
            vendor="Coastal Hospitality Supply",
            recorded_by=owner.id,
        )
    )
    db.add(
        Notification(
            property_id=prop.id,
            type="cleaning_required",
            title="Room 202 requires cleaning",
            message="Garden Terrace Suite (202) is marked as Cleaning after guest departure.",
            severity="warning",
            entity_type="room",
            entity_id=room_objs[3].id,
        )
    )

    _sync_booking_sequences(db)
    db.commit()
