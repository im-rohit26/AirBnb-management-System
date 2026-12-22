# HostLedger PMS — Airbnb & Multi-Source Property Management System

A centralized, manual-entry hospitality Property Management System built for independent property owners managing bookings from Airbnb, Booking.com, WhatsApp, direct phone calls, and walk-in guests.

## Tech Stack
- **Frontend:** React 18, TypeScript, Tailwind CSS, shadcn/ui (Radix UI), React Router, React Hook Form, Zod, Recharts, Lucide Icons
- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2.0, ReportLab (A4 PDF Invoices & Wage Receipts), Argon2, PyJWT
- **Database & Storage:** Supabase PostgreSQL (with Row Level Security migration in `supabase/migrations/001_initial_schema.sql`) & private Supabase Storage (`pms-documents`) with signed URLs (local storage fallback included for offline development).

## Quick Start

### 1. Backend Setup
```bash
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy ..\.env.example .env   # Configure DATABASE_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SMTP_*
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

### 3. Demo Accounts (when `SEED_DEMO_DATA=true`)
- **Owner (Super Admin):** `owner@hostledger.com` / `Owner@12345`
- **Staff Admin (First-login OTP enabled):** `staff@hostledger.com` / `Staff@12345`

### 4. Supabase Production Setup
1. Run `supabase/migrations/001_initial_schema.sql` in your Supabase SQL Editor.
2. Set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `JWT_SECRET_KEY`, and `SMTP_*` in `.env`.
3. Set `SEED_DEMO_DATA=false` and `COOKIE_SECURE=true` for production deployments.

### 5. Running Tests
```bash
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```
