import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_pms.db"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["LOCAL_STORAGE_DIR"] = "./test_storage"

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models.auth import User
from app.seed import seed_initial_data


@pytest.fixture(scope="module")
def client():
    if os.path.exists("./test_pms.db"):
        os.remove("./test_pms.db")
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    seed_initial_data(db)
    db.close()
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("./test_pms.db"):
        os.remove("./test_pms.db")


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_owner_login_and_rbac(client: TestClient):
    resp = client.post("/api/v1/auth/login", json={"email": "owner@hostledger.com", "password": "Owner@12345"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["requires_otp"] is False
    owner_token = data["access_token"]

    # Staff user requires first-time OTP
    staff_resp = client.post("/api/v1/auth/login", json={"email": "staff@hostledger.com", "password": "Staff@12345"})
    assert staff_resp.status_code == 200
    s_data = staff_resp.json()
    assert s_data["requires_otp"] is True
    match = re.search(r"(\d{6})", s_data["dev_otp_hint"])
    assert match is not None
    otp = match.group(1)

    verify_resp = client.post(
        "/api/v1/auth/verify-otp",
        json={"email": "staff@hostledger.com", "otp_code": otp, "challenge_id": s_data["challenge_id"]},
    )
    assert verify_resp.status_code == 200
    staff_token = verify_resp.json()["access_token"]

    # Staff cannot access owner-only user management or financial reports
    assert client.get("/api/v1/users", headers=_auth_header(staff_token)).status_code == 403
    assert client.get("/api/v1/reports/monthly_revenue", headers=_auth_header(staff_token)).status_code == 403
    # Owner can access both
    assert client.get("/api/v1/users", headers=_auth_header(owner_token)).status_code == 200
    assert client.get("/api/v1/reports/monthly_revenue", headers=_auth_header(owner_token)).status_code == 200


def test_seven_day_inactivity_reauth(client: TestClient):
    resp = client.post("/api/v1/auth/login", json={"email": "owner@hostledger.com", "password": "Owner@12345"})
    tokens = resp.json()
    db = SessionLocal()
    user = db.query(User).filter(User.email == "owner@hostledger.com").first()
    old_time = datetime.now(timezone.utc) - timedelta(days=8)
    user.last_password_login_at = old_time
    user.last_active_at = old_time
    db.commit()
    db.close()

    r_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r_ref.status_code == 401
    assert "7 days" in r_ref.json()["detail"]


def test_booking_overlap_commission_and_invoice_workflow(client: TestClient):
    login = client.post("/api/v1/auth/login", json={"email": "owner@hostledger.com", "password": "Owner@12345"})
    hdr = _auth_header(login.json()["access_token"])

    props = client.get("/api/v1/properties", headers=hdr).json()
    prop_id = props[0]["id"]
    rooms = client.get("/api/v1/rooms", headers=hdr).json()
    avail_room = next(r for r in rooms if r["room_number"] == "102")
    guests = client.get("/api/v1/guests", headers=hdr).json()["items"]
    guest_id = guests[0]["id"]

    ci = (date.today() + timedelta(days=20)).isoformat()
    co = (date.today() + timedelta(days=23)).isoformat()

    # Create direct booking -> commission defaults to 0, NO auto-invoice generated
    b_resp = client.post(
        "/api/v1/bookings",
        headers=hdr,
        json={
            "property_id": prop_id,
            "guest_id": guest_id,
            "booking_source": "direct_phone",
            "check_in_date": ci,
            "check_out_date": co,
            "room_ids": [avail_room["id"]],
            "price_per_night": "150.00",
            "cleaning_charges": "30.00",
            "discount_amount": "20.00",
            "tax_amount": "46.00",
            "amount_received": "200.00",
            "payment_method": "card",
        },
    )
    assert b_resp.status_code == 201
    booking = b_resp.json()
    assert booking["nights"] == 3

    # Creating a booking in the seeded year (2026) must advance past BK-2026-0004 (no collision with BK-2026-0001)
    same_year_resp = client.post(
        "/api/v1/bookings",
        headers=hdr,
        json={
            "property_id": prop_id,
            "guest_id": guest_id,
            "booking_source": "direct_phone",
            "check_in_date": "2026-12-20",
            "check_out_date": "2026-12-22",
            "room_ids": [avail_room["id"]],
            "price_per_night": "150.00",
        },
    )
    assert same_year_resp.status_code == 201
    assert same_year_resp.json()["booking_reference"] == "BK-2026-0005"
    assert Decimal(booking["total_amount"]) == Decimal("506.00")  # 450 + 30 - 20 + 46
    assert Decimal(booking["outstanding_amount"]) == Decimal("306.00")
    assert Decimal(booking["commission"]["final_amount"]) == Decimal("0.00")
    assert len(booking["invoices"]) == 0  # MUST NOT auto-generate

    # Overlapping booking for same room must fail with 409
    overlap_resp = client.post(
        "/api/v1/bookings",
        headers=hdr,
        json={
            "property_id": prop_id,
            "guest_id": guest_id,
            "booking_source": "airbnb",
            "check_in_date": (date.today() + timedelta(days=21)).isoformat(),
            "check_out_date": (date.today() + timedelta(days=24)).isoformat(),
            "room_ids": [avail_room["id"]],
            "price_per_night": "150.00",
        },
    )
    assert overlap_resp.status_code == 409

    # Same-day turnover (check-in on co date) MUST succeed
    turn_resp = client.post(
        "/api/v1/bookings",
        headers=hdr,
        json={
            "property_id": prop_id,
            "guest_id": guest_id,
            "booking_source": "airbnb",
            "check_in_date": co,
            "check_out_date": (date.today() + timedelta(days=25)).isoformat(),
            "room_ids": [avail_room["id"]],
            "price_per_night": "150.00",
            "commission_type": "percentage",
            "commission_rate": "15.00",
        },
    )
    assert turn_resp.status_code == 201
    turn_bk = turn_resp.json()
    assert Decimal(turn_bk["commission"]["final_amount"]) == Decimal("45.00")

    # Cancel turnover booking -> room becomes available again
    can_resp = client.post(f"/api/v1/bookings/{turn_bk['id']}/cancel", headers=hdr, json={"reason": "Guest changed plans"})
    assert can_resp.status_code == 200
    assert can_resp.json()["status"] == "cancelled"

    # Explicit Invoice Generation with idempotency key
    inv1 = client.post(
        f"/api/v1/bookings/{booking['id']}/invoices",
        headers=hdr,
        json={"idempotency_key": "idem-test-1", "notes": "Thank you!"},
    )
    assert inv1.status_code == 201
    inv1_data = inv1.json()
    assert inv1_data["invoice_number"].startswith("ESH-")
    assert inv1_data["property_snapshot"]["name"] == "EasyStay Namibia"
    assert inv1_data["property_snapshot"]["bank_account_number"] == "64291630943"

    # Payments dashboard & recording payment against invoice syncs balance
    pay_dash = client.get("/api/v1/payments", headers=hdr)
    assert pay_dash.status_code == 200
    assert pay_dash.json()["summary"]["invoices_awaiting_count"] >= 1

    rec_pay = client.post(
        "/api/v1/payments",
        headers=hdr,
        json={
            "booking_id": booking["id"],
            "invoice_id": inv1_data["id"],
            "amount": "306.00",
            "payment_date": "2026-12-21",
            "payment_method": "bank_transfer",
            "reference_number": "FNB-99102",
        },
    )
    assert rec_pay.status_code == 201
    inv_after_pay = client.get(f"/api/v1/invoices/{inv1_data['id']}", headers=hdr).json()
    assert inv_after_pay["payment_status"] == "paid"
    assert Decimal(inv_after_pay["outstanding_balance"]) == Decimal("0.00")

    pay_csv = client.get("/api/v1/payments/export", headers=hdr)
    assert pay_csv.status_code == 200
    assert "FNB-99102" in pay_csv.text

    # Repeat click with same idempotency_key returns same invoice (no duplicate)
    inv1_dup = client.post(
        f"/api/v1/bookings/{booking['id']}/invoices",
        headers=hdr,
        json={"idempotency_key": "idem-test-1"},
    )
    assert inv1_dup.json()["invoice_number"] == inv1_data["invoice_number"]

    # Download PDF & verify %PDF header
    pdf_resp = client.get(f"/api/v1/invoices/{inv1_data['id']}/pdf", headers=hdr)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    # Signed URL download
    url_resp = client.get(f"/api/v1/invoices/{inv1_data['id']}/download-url", headers=hdr)
    assert url_resp.status_code == 200
    signed_path = url_resp.json()["signed_url"].split("/api/v1")[1]
    assert client.get(f"/api/v1{signed_path}").content.startswith(b"%PDF")

    # Revise invoice -> voids original & creates sequential next invoice
    rev_resp = client.post(
        f"/api/v1/invoices/{inv1_data['id']}/revise",
        headers=hdr,
        json={"reason": "Added airport pickup note"},
    )
    assert rev_resp.status_code == 201
    assert rev_resp.json()["invoice_number"] != inv1_data["invoice_number"]
    assert rev_resp.json()["invoice_type"] == "revised"
    old_check = client.get(f"/api/v1/invoices/{inv1_data['id']}", headers=hdr).json()
    assert old_check["status"] == "void"


def test_staff_daily_wage_payroll_and_receipt(client: TestClient):
    login = client.post("/api/v1/auth/login", json={"email": "owner@hostledger.com", "password": "Owner@12345"})
    hdr = _auth_header(login.json()["access_token"])

    props = client.get("/api/v1/properties", headers=hdr).json()
    prop_id = props[0]["id"]

    # Create staff with $20 daily wage
    s_resp = client.post(
        "/api/v1/staff",
        headers=hdr,
        json={
            "property_id": prop_id,
            "full_name": "Test Cleaner",
            "phone": "+1 555-9999",
            "job_role": "cleaner",
            "joining_date": "2026-01-01",
            "daily_wage": "20.00",
            "payment_preference": "weekly",
        },
    )
    assert s_resp.status_code == 201
    staff_id = s_resp.json()["id"]

    # Mark 2 present (2.0) and 1 half_day (0.5) => 2.5 days * $20 = $50.00
    for d, st in [("2026-06-01", "present"), ("2026-06-02", "present"), ("2026-06-03", "half_day"), ("2026-06-04", "absent")]:
        att = client.post(
            "/api/v1/attendance",
            headers=hdr,
            json={"staff_id": staff_id, "attendance_date": d, "status": st},
        )
        assert att.status_code == 201

    calc = client.get(
        f"/api/v1/staff-payments/calculate?staff_id={staff_id}&period_start=2026-06-01&period_end=2026-06-04",
        headers=hdr,
    ).json()
    assert Decimal(calc["days_worked"]) == Decimal("2.50")
    assert Decimal(calc["gross_salary"]) == Decimal("50.00")

    # Partial payment of $30.00 -> remaining $20.00, NO auto receipt
    pay_resp = client.post(
        "/api/v1/staff-payments",
        headers=hdr,
        json={
            "staff_id": staff_id,
            "payment_date": "2026-06-05",
            "period_start": "2026-06-01",
            "period_end": "2026-06-04",
            "amount_paid": "30.00",
            "payment_method": "cash",
        },
    )
    assert pay_resp.status_code == 201
    pay = pay_resp.json()
    assert Decimal(pay["remaining_balance"]) == Decimal("20.00")
    assert pay["has_receipt"] is False

    # Explicit Generate Receipt -> valid PDF
    rcp_resp = client.post(f"/api/v1/staff-payments/{pay['id']}/receipt", headers=hdr)
    assert rcp_resp.status_code == 201
    assert rcp_resp.json()["has_receipt"] is True
    rcp_pdf = client.get(f"/api/v1/staff-payments/{pay['id']}/receipt/pdf", headers=hdr)
    assert rcp_pdf.status_code == 200
    assert rcp_pdf.content.startswith(b"%PDF")

    # Financial report exports
    csv_resp = client.get("/api/v1/reports/booking_source_performance/export?format=csv", headers=hdr)
    assert csv_resp.status_code == 200
    assert "Booking Source" in csv_resp.text
    pdf_rep = client.get("/api/v1/reports/booking_source_performance/export?format=pdf", headers=hdr)
    assert pdf_rep.status_code == 200
    assert pdf_rep.content.startswith(b"%PDF")


def test_password_reset_duplicate_guest_and_notifications(client: TestClient):
    login = client.post("/api/v1/auth/login", json={"email": "owner@hostledger.com", "password": "Owner@12345"})
    hdr = _auth_header(login.json()["access_token"])

    # Duplicate guest phone check -> 409
    g1 = client.post(
        "/api/v1/guests",
        headers=hdr,
        json={"full_name": "Unique Guest", "phone": "+1 999-0001", "email": "uniq@example.com"},
    )
    assert g1.status_code == 201
    g_dup = client.post(
        "/api/v1/guests",
        headers=hdr,
        json={"full_name": "Another Name", "phone": "+1 999-0001"},
    )
    assert g_dup.status_code == 409

    # Dashboard & Notifications
    dash = client.get("/api/v1/dashboard/summary?period=month", headers=hdr)
    assert dash.status_code == 200
    assert dash.json()["can_view_financials"] is True
    notifs = client.get("/api/v1/notifications", headers=hdr)
    assert notifs.status_code == 200
    assert "items" in notifs.json()

    # Forgot password & Reset via OTP
    fg = client.post("/api/v1/auth/forgot-password", json={"email": "staff@hostledger.com"})
    assert fg.status_code == 200
    otp_match = re.search(r"(\d{6})", fg.json()["dev_otp_hint"])
    assert otp_match is not None
    rst = client.post(
        "/api/v1/auth/reset-password",
        json={
            "email": "staff@hostledger.com",
            "otp_code": otp_match.group(1),
            "new_password": "NewStaffPassword@99",
        },
    )
    assert rst.status_code == 200
    relogin = client.post(
        "/api/v1/auth/login",
        json={"email": "staff@hostledger.com", "password": "NewStaffPassword@99"},
    )
    assert relogin.status_code == 200
    assert relogin.json()["requires_otp"] is False


def test_delete_endpoints_and_guards(client: TestClient):
    login = client.post("/api/v1/auth/login", json={"email": "owner@hostledger.com", "password": "Owner@12345"})
    assert login.status_code == 200
    hdr = _auth_header(login.json()["access_token"])

    props = client.get("/api/v1/properties", headers=hdr).json()
    prop_id = props[0]["id"]

    # Create disposable room & guest
    rm = client.post(
        "/api/v1/rooms",
        headers=hdr,
        json={
            "property_id": prop_id,
            "room_number": "999",
            "room_name": "Test Delete Suite",
            "room_type": "Suite",
            "max_occupancy": 2,
            "default_price_per_night": "100.00",
        },
    )
    assert rm.status_code == 201
    room_id = rm.json()["id"]

    gs = client.post(
        "/api/v1/guests",
        headers=hdr,
        json={"full_name": "Delete Guard Guest", "phone": "+264 81 555 0199"},
    )
    assert gs.status_code == 201
    guest_id = gs.json()["id"]

    ci = (date.today() + timedelta(days=60)).isoformat()
    co = (date.today() + timedelta(days=62)).isoformat()
    bk = client.post(
        "/api/v1/bookings",
        headers=hdr,
        json={
            "property_id": prop_id,
            "guest_id": guest_id,
            "booking_source": "direct_phone",
            "check_in_date": ci,
            "check_out_date": co,
            "room_ids": [room_id],
            "price_per_night": "100.00",
            "amount_received": "50.00",
            "payment_method": "cash",
        },
    )
    assert bk.status_code == 201
    booking = bk.json()
    booking_id = booking["id"]
    payment_id = booking["payments"][0]["id"]

    # Generate invoice
    inv = client.post(f"/api/v1/bookings/{booking_id}/invoices", headers=hdr, json={})
    assert inv.status_code == 201
    invoice_id = inv.json()["id"]

    # Guards prevent deleting room, guest, or booking while active/linked
    assert client.delete(f"/api/v1/rooms/{room_id}", headers=hdr).status_code == 400
    assert client.delete(f"/api/v1/guests/{guest_id}", headers=hdr).status_code == 400
    assert client.delete(f"/api/v1/bookings/{booking_id}", headers=hdr).status_code == 400

    # Delete guest payment -> recalculates booking and syncs invoice
    del_pay = client.delete(f"/api/v1/payments/{payment_id}", headers=hdr)
    assert del_pay.status_code == 200
    refreshed_bk = client.get(f"/api/v1/bookings/{booking_id}", headers=hdr).json()
    assert Decimal(refreshed_bk["amount_received"]) == Decimal("0.00")
    assert refreshed_bk["payment_status"] == "unpaid"
    refreshed_inv = client.get(f"/api/v1/invoices/{invoice_id}", headers=hdr).json()
    assert refreshed_inv["payment_status"] == "unpaid"

    # Still cannot delete booking until active invoice is voided
    assert client.delete(f"/api/v1/bookings/{booking_id}", headers=hdr).status_code == 400
    assert client.post(f"/api/v1/invoices/{invoice_id}/void", headers=hdr, json={"reason": "Cleanup"}).status_code == 200

    # Now booking, room, and guest can be deleted
    assert client.delete(f"/api/v1/bookings/{booking_id}", headers=hdr).status_code == 200
    assert client.get(f"/api/v1/bookings/{booking_id}", headers=hdr).status_code == 404
    assert client.delete(f"/api/v1/rooms/{room_id}", headers=hdr).status_code == 200
    assert client.delete(f"/api/v1/guests/{guest_id}", headers=hdr).status_code == 200

    # Staff, Attendance, and Staff Payment (including receipt cascade) delete
    st = client.post(
        "/api/v1/staff",
        headers=hdr,
        json={
            "property_id": prop_id,
            "full_name": "Temp Cleaner",
            "phone": "+264 81 555 0200",
            "job_role": "cleaner",
            "joining_date": date.today().isoformat(),
            "daily_wage": "30.00",
        },
    )
    assert st.status_code == 201
    staff_id = st.json()["id"]

    att_day = (date.today() - timedelta(days=1)).isoformat()
    att = client.post(
        "/api/v1/attendance",
        headers=hdr,
        json={"staff_id": staff_id, "attendance_date": att_day, "status": "present"},
    )
    assert att.status_code == 201
    att_id = att.json()["id"]

    sp = client.post(
        "/api/v1/staff-payments",
        headers=hdr,
        json={
            "staff_id": staff_id,
            "payment_date": date.today().isoformat(),
            "period_start": att_day,
            "period_end": att_day,
            "amount_paid": "30.00",
            "payment_method": "cash",
        },
    )
    assert sp.status_code == 201
    sp_id = sp.json()["id"]
    assert client.post(f"/api/v1/staff-payments/{sp_id}/receipt", headers=hdr).status_code == 201

    assert client.delete(f"/api/v1/staff-payments/{sp_id}", headers=hdr).status_code == 200
    assert client.delete(f"/api/v1/attendance/{att_id}", headers=hdr).status_code == 200
    assert client.delete(f"/api/v1/staff/{staff_id}", headers=hdr).status_code == 200

    # User delete + self-delete guard
    me = client.get("/api/v1/auth/me", headers=hdr).json()
    assert client.delete(f"/api/v1/users/{me['id']}", headers=hdr).status_code == 400
    usr = client.post(
        "/api/v1/users",
        headers=hdr,
        json={
            "full_name": "Temp Admin",
            "email": "temp.delete@hostledger.com",
            "password": "TempPassword@123",
            "role_name": "staff_admin",
        },
    )
    assert usr.status_code == 201
    assert client.delete(f"/api/v1/users/{usr.json()['id']}", headers=hdr).status_code == 200
