-- ============================================================================
-- Airbnb Property Management System (PMS) - Supabase PostgreSQL Schema
-- 21+ Normalized Tables, Indexes, Triggers, Sequences & Row Level Security
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "btree_gist";

-- Helper trigger function for updated_at
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 1. user_roles
CREATE TABLE IF NOT EXISTS user_roles (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name VARCHAR(50) NOT NULL UNIQUE, -- 'super_admin', 'staff_admin'
  display_name VARCHAR(100) NOT NULL,
  description TEXT,
  is_system BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. users
CREATE TABLE IF NOT EXISTS users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  role_id UUID NOT NULL REFERENCES user_roles(id),
  full_name VARCHAR(150) NOT NULL,
  email VARCHAR(255) NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  phone VARCHAR(50),
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  is_first_login BOOLEAN NOT NULL DEFAULT TRUE,
  email_verified_at TIMESTAMPTZ,
  last_password_login_at TIMESTAMPTZ,
  last_active_at TIMESTAMPTZ,
  failed_login_attempts INTEGER NOT NULL DEFAULT 0,
  locked_until TIMESTAMPTZ,
  deleted_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email) WHERE deleted_at IS NULL;

-- 3. user_permissions
CREATE TABLE IF NOT EXISTS user_permissions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  module VARCHAR(60) NOT NULL,
  can_view BOOLEAN NOT NULL DEFAULT FALSE,
  can_create BOOLEAN NOT NULL DEFAULT FALSE,
  can_edit BOOLEAN NOT NULL DEFAULT FALSE,
  can_delete BOOLEAN NOT NULL DEFAULT FALSE,
  can_export BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (user_id, module)
);

-- 4. auth_sessions (stores refresh tokens & OTP challenges)
CREATE TABLE IF NOT EXISTS auth_sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  session_type VARCHAR(30) NOT NULL DEFAULT 'refresh', -- 'refresh', 'otp_first_login', 'otp_password_reset'
  refresh_token_hash TEXT UNIQUE,
  otp_hash TEXT,
  otp_expires_at TIMESTAMPTZ,
  otp_attempts INTEGER NOT NULL DEFAULT 0,
  otp_last_sent_at TIMESTAMPTZ,
  otp_verified_at TIMESTAMPTZ,
  user_agent TEXT,
  ip_address VARCHAR(64),
  expires_at TIMESTAMPTZ NOT NULL,
  revoked_at TIMESTAMPTZ,
  last_used_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id, session_type);

-- 5. properties
CREATE TABLE IF NOT EXISTS properties (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name VARCHAR(200) NOT NULL,
  address TEXT NOT NULL,
  country VARCHAR(100) NOT NULL,
  city VARCHAR(100) NOT NULL,
  contact_number VARCHAR(50) NOT NULL,
  email VARCHAR(255) NOT NULL,
  currency VARCHAR(10) NOT NULL DEFAULT 'USD',
  currency_symbol VARCHAR(10) NOT NULL DEFAULT '$',
  tax_id VARCHAR(100),
  default_tax_rate NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
  logo_storage_path TEXT,
  timezone VARCHAR(64) NOT NULL DEFAULT 'UTC',
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. property_settings
CREATE TABLE IF NOT EXISTS property_settings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  property_id UUID NOT NULL UNIQUE REFERENCES properties(id) ON DELETE CASCADE,
  invoice_prefix VARCHAR(20) NOT NULL DEFAULT 'INV',
  receipt_prefix VARCHAR(20) NOT NULL DEFAULT 'RCP',
  booking_prefix VARCHAR(20) NOT NULL DEFAULT 'BK',
  default_checkin_time VARCHAR(10) NOT NULL DEFAULT '14:00',
  default_checkout_time VARCHAR(10) NOT NULL DEFAULT '11:00',
  invoice_terms TEXT DEFAULT 'Payment due upon check-in unless otherwise agreed. Thank you for staying with us.',
  invoice_footer_note TEXT DEFAULT 'This is a computer-generated invoice.',
  paid_leave_days_per_month NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
  session_inactivity_days INTEGER NOT NULL DEFAULT 7,
  email_notifications_enabled BOOLEAN NOT NULL DEFAULT FALSE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. rooms
CREATE TABLE IF NOT EXISTS rooms (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  property_id UUID NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
  room_number VARCHAR(50) NOT NULL,
  room_name VARCHAR(150) NOT NULL,
  room_type VARCHAR(100) NOT NULL,
  description TEXT,
  max_occupancy INTEGER NOT NULL DEFAULT 2 CHECK (max_occupancy > 0),
  default_price_per_night NUMERIC(12, 2) NOT NULL CHECK (default_price_per_night >= 0),
  amenities JSONB NOT NULL DEFAULT '[]'::jsonb,
  status VARCHAR(30) NOT NULL DEFAULT 'available'
    CHECK (status IN ('available', 'occupied', 'cleaning', 'maintenance', 'out_of_service')),
  deleted_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (property_id, room_number)
);
CREATE INDEX IF NOT EXISTS idx_rooms_property_status ON rooms(property_id, status) WHERE deleted_at IS NULL;

-- 8. guests
CREATE TABLE IF NOT EXISTS guests (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  full_name VARCHAR(200) NOT NULL,
  email VARCHAR(255),
  phone VARCHAR(60) NOT NULL,
  country VARCHAR(100),
  nationality VARCHAR(100),
  id_type VARCHAR(60),
  id_number VARCHAR(100),
  address TEXT,
  notes TEXT,
  deleted_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_guests_search ON guests(full_name, phone, email) WHERE deleted_at IS NULL;

-- 9. bookings
CREATE TABLE IF NOT EXISTS bookings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_reference VARCHAR(40) NOT NULL UNIQUE,
  property_id UUID NOT NULL REFERENCES properties(id),
  guest_id UUID NOT NULL REFERENCES guests(id),
  booking_source VARCHAR(40) NOT NULL
    CHECK (booking_source IN ('airbnb', 'booking_com', 'other_ota', 'direct_phone', 'whatsapp', 'walk_in', 'other')),
  external_reference VARCHAR(120),
  check_in_date DATE NOT NULL,
  check_in_time VARCHAR(10) NOT NULL DEFAULT '14:00',
  check_out_date DATE NOT NULL,
  check_out_time VARCHAR(10) NOT NULL DEFAULT '11:00',
  nights INTEGER NOT NULL CHECK (nights > 0),
  adults INTEGER NOT NULL DEFAULT 1 CHECK (adults > 0),
  children INTEGER NOT NULL DEFAULT 0 CHECK (children >= 0),
  num_rooms INTEGER NOT NULL DEFAULT 1 CHECK (num_rooms > 0),
  status VARCHAR(30) NOT NULL DEFAULT 'confirmed'
    CHECK (status IN ('inquiry', 'confirmed', 'checked_in', 'checked_out', 'cancelled', 'no_show')),
  price_per_night NUMERIC(12, 2) NOT NULL CHECK (price_per_night >= 0),
  accommodation_amount NUMERIC(12, 2) NOT NULL CHECK (accommodation_amount >= 0),
  additional_charges NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (additional_charges >= 0),
  extra_guest_charges NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (extra_guest_charges >= 0),
  cleaning_charges NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (cleaning_charges >= 0),
  discount_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (discount_amount >= 0),
  tax_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (tax_amount >= 0),
  total_amount NUMERIC(12, 2) NOT NULL CHECK (total_amount >= 0),
  amount_received NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (amount_received >= 0),
  outstanding_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (outstanding_amount >= 0),
  payment_method VARCHAR(40),
  payment_status VARCHAR(30) NOT NULL DEFAULT 'unpaid'
    CHECK (payment_status IN ('unpaid', 'partial', 'paid', 'refunded')),
  notes TEXT,
  created_by UUID REFERENCES users(id),
  cancelled_at TIMESTAMPTZ,
  cancellation_reason TEXT,
  deleted_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CHECK (check_out_date > check_in_date)
);
CREATE INDEX IF NOT EXISTS idx_bookings_dates ON bookings(check_in_date, check_out_date) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bookings_guest ON bookings(guest_id);

-- 10. booking_rooms
CREATE TABLE IF NOT EXISTS booking_rooms (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_id UUID NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
  room_id UUID NOT NULL REFERENCES rooms(id),
  nightly_rate NUMERIC(12, 2) NOT NULL CHECK (nightly_rate >= 0),
  check_in_date DATE NOT NULL,
  check_out_date DATE NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (booking_id, room_id)
);
CREATE INDEX IF NOT EXISTS idx_booking_rooms_room_dates ON booking_rooms(room_id, check_in_date, check_out_date);

-- 11. booking_payments
CREATE TABLE IF NOT EXISTS booking_payments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_id UUID NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
  amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
  payment_date DATE NOT NULL,
  payment_method VARCHAR(40) NOT NULL,
  reference_number VARCHAR(120),
  notes TEXT,
  recorded_by UUID REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 12. booking_commissions
CREATE TABLE IF NOT EXISTS booking_commissions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_id UUID NOT NULL UNIQUE REFERENCES bookings(id) ON DELETE CASCADE,
  is_applicable BOOLEAN NOT NULL DEFAULT FALSE,
  platform_name VARCHAR(100),
  commission_type VARCHAR(20) NOT NULL DEFAULT 'percentage' CHECK (commission_type IN ('percentage', 'fixed')),
  commission_rate NUMERIC(8, 2) NOT NULL DEFAULT 0.00 CHECK (commission_rate >= 0),
  calculated_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (calculated_amount >= 0),
  final_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00 CHECK (final_amount >= 0),
  is_overridden BOOLEAN NOT NULL DEFAULT FALSE,
  net_amount_after_commission NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  notes TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Sequential document counters (concurrency-safe via SELECT ... FOR UPDATE)
CREATE TABLE IF NOT EXISTS document_sequences (
  doc_key VARCHAR(40) PRIMARY KEY, -- e.g. 'INV-2026', 'RCP-2026', 'BK-2026', 'PAY-2026'
  last_number INTEGER NOT NULL DEFAULT 0,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 13. invoices
CREATE TABLE IF NOT EXISTS invoices (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  invoice_number VARCHAR(40) NOT NULL UNIQUE,
  booking_id UUID NOT NULL REFERENCES bookings(id),
  property_id UUID NOT NULL REFERENCES properties(id),
  guest_id UUID NOT NULL REFERENCES guests(id),
  invoice_type VARCHAR(30) NOT NULL DEFAULT 'standard' CHECK (invoice_type IN ('standard', 'revised', 'credit_note')),
  parent_invoice_id UUID REFERENCES invoices(id),
  idempotency_key VARCHAR(128) UNIQUE,
  issue_date DATE NOT NULL,
  due_date DATE,
  status VARCHAR(20) NOT NULL DEFAULT 'issued' CHECK (status IN ('issued', 'void', 'credited')),
  payment_status VARCHAR(20) NOT NULL DEFAULT 'unpaid' CHECK (payment_status IN ('unpaid', 'partial', 'paid')),
  currency VARCHAR(10) NOT NULL DEFAULT 'USD',
  currency_symbol VARCHAR(10) NOT NULL DEFAULT '$',
  subtotal NUMERIC(12, 2) NOT NULL,
  discount_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  tax_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  total_amount NUMERIC(12, 2) NOT NULL,
  amount_paid NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  outstanding_balance NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  payment_method VARCHAR(40),
  payment_reference VARCHAR(120),
  property_snapshot JSONB NOT NULL,
  guest_snapshot JSONB NOT NULL,
  stay_snapshot JSONB NOT NULL,
  notes TEXT,
  terms_and_conditions TEXT,
  pdf_storage_path TEXT,
  generated_by UUID REFERENCES users(id),
  generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  void_reason TEXT,
  voided_at TIMESTAMPTZ,
  voided_by UUID REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_invoices_booking ON invoices(booking_id);
CREATE INDEX IF NOT EXISTS idx_invoices_guest ON invoices(guest_id);

-- 14. invoice_items
CREATE TABLE IF NOT EXISTS invoice_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  invoice_id UUID NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
  sort_order INTEGER NOT NULL DEFAULT 0,
  description VARCHAR(255) NOT NULL,
  quantity NUMERIC(8, 2) NOT NULL DEFAULT 1.00,
  unit_price NUMERIC(12, 2) NOT NULL,
  amount NUMERIC(12, 2) NOT NULL,
  item_type VARCHAR(30) NOT NULL DEFAULT 'room',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 15. staff
CREATE TABLE IF NOT EXISTS staff (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  property_id UUID NOT NULL REFERENCES properties(id),
  full_name VARCHAR(200) NOT NULL,
  phone VARCHAR(60) NOT NULL,
  email VARCHAR(255),
  address TEXT,
  job_role VARCHAR(60) NOT NULL CHECK (job_role IN ('housekeeper', 'cleaner', 'maintenance', 'security', 'receptionist', 'other')),
  joining_date DATE NOT NULL,
  employment_status VARCHAR(30) NOT NULL DEFAULT 'active' CHECK (employment_status IN ('active', 'on_leave', 'inactive', 'terminated')),
  daily_wage NUMERIC(12, 2) NOT NULL CHECK (daily_wage >= 0),
  payment_preference VARCHAR(30) NOT NULL DEFAULT 'monthly' CHECK (payment_preference IN ('daily', 'weekly', 'monthly', 'custom')),
  bank_details TEXT,
  emergency_contact TEXT,
  notes TEXT,
  deleted_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 16. staff_attendance
CREATE TABLE IF NOT EXISTS staff_attendance (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  staff_id UUID NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
  attendance_date DATE NOT NULL,
  status VARCHAR(20) NOT NULL CHECK (status IN ('present', 'half_day', 'absent', 'paid_leave')),
  work_units NUMERIC(4, 2) NOT NULL CHECK (work_units IN (0.00, 0.50, 1.00)),
  notes TEXT,
  recorded_by UUID REFERENCES users(id),
  updated_by UUID REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (staff_id, attendance_date)
);

-- 17. staff_payments
CREATE TABLE IF NOT EXISTS staff_payments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  payment_reference VARCHAR(40) NOT NULL UNIQUE,
  staff_id UUID NOT NULL REFERENCES staff(id),
  property_id UUID NOT NULL REFERENCES properties(id),
  payment_date DATE NOT NULL,
  period_start DATE NOT NULL,
  period_end DATE NOT NULL,
  days_worked NUMERIC(6, 2) NOT NULL CHECK (days_worked >= 0),
  daily_wage_snapshot NUMERIC(12, 2) NOT NULL CHECK (daily_wage_snapshot >= 0),
  gross_salary NUMERIC(12, 2) NOT NULL CHECK (gross_salary >= 0),
  previous_outstanding NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  advance_deducted NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  advance_paid NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  amount_paid NUMERIC(12, 2) NOT NULL CHECK (amount_paid >= 0),
  remaining_balance NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
  payment_method VARCHAR(40) NOT NULL,
  transaction_reference VARCHAR(120),
  idempotency_key VARCHAR(128) UNIQUE,
  notes TEXT,
  recorded_by UUID REFERENCES users(id),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 18. staff_payment_receipts
CREATE TABLE IF NOT EXISTS staff_payment_receipts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  receipt_number VARCHAR(40) NOT NULL UNIQUE,
  staff_payment_id UUID NOT NULL UNIQUE REFERENCES staff_payments(id),
  staff_id UUID NOT NULL REFERENCES staff(id),
  issue_date DATE NOT NULL,
  pdf_storage_path TEXT,
  snapshot JSONB NOT NULL,
  generated_by UUID REFERENCES users(id),
  generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 19. expenses
CREATE TABLE IF NOT EXISTS expenses (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  property_id UUID NOT NULL REFERENCES properties(id),
  category VARCHAR(50) NOT NULL CHECK (category IN ('utilities', 'maintenance', 'supplies', 'marketing', 'taxes', 'other')),
  description VARCHAR(255) NOT NULL,
  amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
  expense_date DATE NOT NULL,
  payment_method VARCHAR(40) NOT NULL,
  vendor VARCHAR(150),
  reference_number VARCHAR(120),
  notes TEXT,
  recorded_by UUID REFERENCES users(id),
  deleted_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 20. notifications
CREATE TABLE IF NOT EXISTS notifications (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  property_id UUID REFERENCES properties(id),
  type VARCHAR(60) NOT NULL,
  title VARCHAR(200) NOT NULL,
  message TEXT NOT NULL,
  severity VARCHAR(20) NOT NULL DEFAULT 'info' CHECK (severity IN ('info', 'warning', 'urgent')),
  entity_type VARCHAR(50),
  entity_id UUID,
  is_read BOOLEAN NOT NULL DEFAULT FALSE,
  read_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 21. audit_logs
CREATE TABLE IF NOT EXISTS audit_logs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID REFERENCES users(id),
  action VARCHAR(80) NOT NULL,
  entity_type VARCHAR(60) NOT NULL,
  entity_id VARCHAR(80),
  old_values JSONB,
  new_values JSONB,
  ip_address VARCHAR(64),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_entity ON audit_logs(entity_type, entity_id);

-- ============================================================================
-- Row Level Security (RLS) Policies for Supabase
-- ============================================================================
DO $$
DECLARE
  tbl TEXT;
BEGIN
  FOR tbl IN
    SELECT unnest(ARRAY[
      'user_roles','users','user_permissions','auth_sessions','properties',
      'property_settings','rooms','guests','bookings','booking_rooms',
      'booking_payments','booking_commissions','document_sequences','invoices',
      'invoice_items','staff','staff_attendance','staff_payments',
      'staff_payment_receipts','expenses','notifications','audit_logs'
    ])
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
    -- Allow service_role (FastAPI backend) full access; deny anonymous PostgREST access
    EXECUTE format('DROP POLICY IF EXISTS "service_role_full_access_%I" ON %I;', tbl, tbl);
    EXECUTE format(
      'CREATE POLICY "service_role_full_access_%I" ON %I FOR ALL TO service_role USING (true) WITH CHECK (true);',
      tbl, tbl
    );
  END LOOP;
END $$;

-- Private Supabase Storage bucket for invoices & staff payment receipts
INSERT INTO storage.buckets (id, name, public)
VALUES ('pms-documents', 'pms-documents', false)
ON CONFLICT (id) DO NOTHING;

DROP POLICY IF EXISTS "service_role_storage_access" ON storage.objects;
CREATE POLICY "service_role_storage_access" ON storage.objects
  FOR ALL TO service_role
  USING (bucket_id = 'pms-documents')
  WITH CHECK (bucket_id = 'pms-documents');
