from contextlib import asynccontextmanager
import hashlib
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import inspect, text

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.models import *  # noqa: F401, F403
from app.modules.attendance.router import router as attendance_router
from app.modules.auth.router import router as auth_router
from app.modules.booking_payments.router import router as booking_payments_router
from app.modules.bookings.router import router as bookings_router
from app.modules.expenses.router import router as expenses_router
from app.modules.guests.router import router as guests_router
from app.modules.invoices.router import router as invoices_router
from app.modules.notifications.router import router as notifications_router
from app.modules.payments.router import router as payments_router
from app.modules.properties.router import router as properties_router
from app.modules.reports.router import router as reports_router
from app.modules.rooms.router import router as rooms_router
from app.modules.staff.router import router as staff_router
from app.modules.users.router import router as users_router
from app.seed import seed_initial_data
from app.services.storage_service import storage_service

settings = get_settings()
LOGO_FILE = Path(__file__).resolve().parent / "assets" / "logo.jpeg"


def _ensure_schema_columns() -> None:
    """Safely add newly introduced columns on existing SQLite or PostgreSQL databases."""
    inspector = inspect(engine)
    if "properties" not in inspector.get_table_names():
        return
    existing = {c["name"] for c in inspector.get_columns("properties")}
    new_cols = [
        ("registration_no", "VARCHAR(100) DEFAULT '16657091'"),
        ("website", "VARCHAR(255) DEFAULT 'www.easystaynamibia.com'"),
        ("bank_name", "VARCHAR(150) DEFAULT 'FNB Namibia'"),
        ("bank_account_name", "VARCHAR(150) DEFAULT 'EasyStay Homes'"),
        ("bank_account_number", "VARCHAR(100) DEFAULT '64291630943'"),
    ]
    with engine.begin() as conn:
        for col_name, col_def in new_cols:
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE properties ADD COLUMN {col_name} {col_def}"))


def _ensure_schema_indexes() -> None:
    """Safely create performance indexes on existing SQLite or PostgreSQL databases."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    index_specs = [
        ("bookings", "ix_bookings_deleted_at", "deleted_at"),
        ("bookings", "ix_bookings_status", "status"),
        ("bookings", "ix_bookings_property_id", "property_id"),
        ("bookings", "ix_bookings_source", "booking_source"),
        ("bookings", "ix_bookings_payment_status", "payment_status"),
        ("booking_rooms", "ix_booking_rooms_booking_id", "booking_id"),
        ("booking_payments", "ix_booking_payments_booking_id", "booking_id"),
        ("booking_payments", "ix_booking_payments_payment_date", "payment_date"),
        ("invoices", "ix_invoices_issue_date", "issue_date"),
        ("invoices", "ix_invoices_status", "status"),
        ("rooms", "ix_rooms_property_deleted_status", "property_id, deleted_at, status"),
        ("guests", "ix_guests_deleted_at", "deleted_at"),
        ("expenses", "ix_expenses_deleted_at", "deleted_at"),
        ("staff", "ix_staff_deleted_status", "deleted_at, employment_status"),
        ("staff_attendance", "ix_staff_attendance_staff_date", "staff_id, attendance_date"),
        ("staff_payments", "ix_staff_payments_payment_date", "payment_date"),
        ("staff_payments", "ix_staff_payments_period_end", "period_end"),
    ]
    with engine.begin() as conn:
        for table_name, idx_name, cols in index_specs:
            if table_name in tables:
                conn.execute(text(f"CREATE INDEX IF NOT EXISTS {idx_name} ON {table_name} ({cols})"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_schema_columns()
    _ensure_schema_indexes()
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.1.0",
    description="EasyStay Namibia — Manual Airbnb & Multi-Channel Property Management System",
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health_check():
    return {"status": "ok", "app": settings.APP_NAME}


@app.get("/api/v1/brand/logo")
def get_brand_logo(request: Request):
    if not LOGO_FILE.exists():
        raise HTTPException(status_code=404, detail="Brand logo not found.")
    data = LOGO_FILE.read_bytes()
    etag = f'"{hashlib.md5(data).hexdigest()}"'
    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": "public, max-age=86400"},
        )
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"ETag": etag, "Cache-Control": "public, max-age=86400"},
    )


@app.get("/api/v1/storage/signed")
def serve_signed_local_file(
    path: str = Query(...),
    exp: int = Query(...),
    sig: str = Query(...),
):
    if not storage_service.verify_local_signature(path, exp, sig):
        raise HTTPException(status_code=403, detail="Signed URL is invalid or expired.")
    try:
        data = storage_service.download_bytes(path)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="File not found.")
    media_type = "application/pdf" if path.lower().endswith(".pdf") else "application/octet-stream"
    if path.lower().endswith(".png"):
        media_type = "image/png"
    elif path.lower().endswith(".jpg") or path.lower().endswith(".jpeg"):
        media_type = "image/jpeg"
    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=300"},
    )


API_PREFIX = "/api/v1"
app.include_router(auth_router, prefix=API_PREFIX)
app.include_router(users_router, prefix=API_PREFIX)
app.include_router(properties_router, prefix=API_PREFIX)
app.include_router(rooms_router, prefix=API_PREFIX)
app.include_router(guests_router, prefix=API_PREFIX)
app.include_router(bookings_router, prefix=API_PREFIX)
app.include_router(invoices_router, prefix=API_PREFIX)
app.include_router(booking_payments_router, prefix=API_PREFIX)
app.include_router(staff_router, prefix=API_PREFIX)
app.include_router(attendance_router, prefix=API_PREFIX)
app.include_router(payments_router, prefix=API_PREFIX)
app.include_router(expenses_router, prefix=API_PREFIX)
app.include_router(reports_router, prefix=API_PREFIX)
app.include_router(notifications_router, prefix=API_PREFIX)
