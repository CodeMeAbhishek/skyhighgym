# Proposed Database Schema & Domain Model

All tables are tenant-scoped (`tenant_id`) to ensure strict isolation across gym branches.

## 1. Core Tenant & Member Entities
```sql
CREATE TABLE tenants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    subdomain VARCHAR(100) UNIQUE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE TABLE members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    client_id VARCHAR(50) NOT NULL,
    first_name VARCHAR(100) NOT NULL,
    last_name VARCHAR(100) NOT NULL,
    phone_e164 VARCHAR(20) NOT NULL, -- Normalized e.g. +919876543210
    email VARCHAR(255),
    gender VARCHAR(20),
    date_of_birth DATE,
    anniversary_date DATE,
    emergency_contact_name VARCHAR(100),
    emergency_contact_phone VARCHAR(20),
    referred_by_member_id UUID REFERENCES members(id) ON DELETE SET NULL,
    status VARCHAR(50) DEFAULT 'ACTIVE', -- ACTIVE, INACTIVE, FROZEN, SUSPENDED
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT uk_tenant_member_phone UNIQUE (tenant_id, phone_e164),
    CONSTRAINT uk_tenant_client_id UNIQUE (tenant_id, client_id)
);
```

## 2. Hardware & Device User Mapping Entities
```sql
CREATE TABLE devices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    serial_number VARCHAR(100) NOT NULL,
    name VARCHAR(100) NOT NULL,
    device_type VARCHAR(50) DEFAULT 'FACE',
    model_number VARCHAR(100) DEFAULT 'AI MARS',
    ip_address INET,
    last_seen_at TIMESTAMP WITH TIME ZONE,
    is_active BOOLEAN DEFAULT TRUE,
    CONSTRAINT uk_tenant_device_serial UNIQUE (tenant_id, serial_number)
);

-- Hardware Confirmation: Terminal user ID is the member's 10-digit mobile number.
-- This table stores device mappings and legacy overrides where needed.
CREATE TABLE device_user_mappings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    device_id UUID REFERENCES devices(id) ON DELETE CASCADE,
    member_id UUID REFERENCES members(id) ON DELETE SET NULL,
    device_user_id VARCHAR(50) NOT NULL, -- The numeric terminal PIN (e.g. '842254')
    mapping_source VARCHAR(50) DEFAULT 'MIGRATION', -- MIGRATION, MANUAL_LINK, AUTO_PROVISION
    is_active BOOLEAN DEFAULT TRUE,
    last_synced_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT uk_device_user_id UNIQUE (device_id, device_user_id)
);

CREATE TABLE attendance_ingest_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    device_id UUID REFERENCES devices(id) ON DELETE SET NULL,
    device_user_id VARCHAR(50) NOT NULL,
    punch_time TIMESTAMP WITH TIME ZONE NOT NULL,
    verify_type VARCHAR(50) DEFAULT 'FACE',
    raw_payload TEXT,
    is_mapped BOOLEAN DEFAULT FALSE,
    ingested_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

## 3. Memberships, Billing & Payments
```sql
CREATE TABLE membership_packages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    category VARCHAR(50) NOT NULL, -- GENERAL_TRAINING, PT, COMPLETE_FITNESS, GROUP_EX
    duration_value INT NOT NULL,
    duration_unit VARCHAR(20) DEFAULT 'MONTHS', -- DAYS, WEEKS, MONTHS
    session_limit INT,
    rack_rate NUMERIC(10, 2) NOT NULL,
    base_rate NUMERIC(10, 2) NOT NULL,
    tax_rate_percent NUMERIC(5, 2) DEFAULT 18.00,
    is_active BOOLEAN DEFAULT TRUE
);

CREATE TABLE subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    member_id UUID REFERENCES members(id) ON DELETE CASCADE,
    package_id UUID REFERENCES membership_packages(id) ON DELETE RESTRICT,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    add_on_days INT DEFAULT 0,
    status VARCHAR(50) DEFAULT 'ACTIVE', -- ACTIVE, EXPIRED, FROZEN, TRANSFERRED
    assigned_trainer_id UUID,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE TABLE payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    subscription_id UUID REFERENCES subscriptions(id) ON DELETE CASCADE,
    invoice_number VARCHAR(100) NOT NULL,
    amount_paid NUMERIC(10, 2) NOT NULL,
    balance_due NUMERIC(10, 2) DEFAULT 0.00,
    due_date DATE,
    cgst_amount NUMERIC(10, 2) DEFAULT 0.00,
    sgst_amount NUMERIC(10, 2) DEFAULT 0.00,
    payment_mode VARCHAR(50) NOT NULL, -- CASH, UPI, CARD, CHEQUE, BANK_TRANSFER
    transaction_reference VARCHAR(100),
    paid_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT uk_tenant_invoice_number UNIQUE (tenant_id, invoice_number)
);
```
