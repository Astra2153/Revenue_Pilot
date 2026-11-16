-- =====================================================================
-- RevenuePilot — Supabase Schema (Step 1)
-- Covers: core analytics data, CRM, departments/employees/RBAC, audit log
-- Run this in the Supabase SQL editor on a fresh project.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 0. Extensions
-- ---------------------------------------------------------------------
create extension if not exists "uuid-ossp";

-- ---------------------------------------------------------------------
-- 1. Departments, Employees, Roles (RBAC foundation)
-- ---------------------------------------------------------------------
create table departments (
    id uuid primary key default uuid_generate_v4(),
    name text not null unique,              -- 'Sales', 'Marketing', 'Finance', 'Customer Intelligence'
    created_at timestamptz not null default now()
);

-- app_role mirrors auth.users via a profile row; one row per authenticated user
create type app_role as enum ('admin', 'manager', 'employee');

create table employees (
    id uuid primary key default uuid_generate_v4(),
    auth_user_id uuid unique references auth.users(id) on delete cascade,
    full_name text not null,
    email text not null unique,
    department_id uuid references departments(id) on delete set null,
    role app_role not null default 'employee',
    manager_id uuid references employees(id) on delete set null,  -- self-referencing: who they report to
    created_at timestamptz not null default now()
);

create index idx_employees_department on employees(department_id);
create index idx_employees_manager on employees(manager_id);

-- ---------------------------------------------------------------------
-- 2. Customers (shared master table)
-- ---------------------------------------------------------------------
create table customers (
    customer_id text primary key,           -- e.g. 'CUST-00001'
    segment text not null,                  -- SMB / Mid-Market / Enterprise
    region text not null,
    signup_date date not null,
    created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------
-- 3. Sales transactions
-- ---------------------------------------------------------------------
create table sales_transactions (
    transaction_id text primary key,
    customer_id text not null references customers(customer_id) on delete cascade,
    date date not null,
    region text not null,
    product_category text not null,
    sales_channel text not null,
    revenue numeric(12,2) not null,
    units_sold integer not null,
    created_at timestamptz not null default now()
);

create index idx_sales_customer on sales_transactions(customer_id);
create index idx_sales_date on sales_transactions(date);
create index idx_sales_region on sales_transactions(region);

-- ---------------------------------------------------------------------
-- 4. Marketing campaigns (monthly, per channel)
-- ---------------------------------------------------------------------
create table marketing_campaigns (
    id uuid primary key default uuid_generate_v4(),
    month date not null,                    -- first-of-month convention
    channel text not null,
    spend numeric(12,2) not null,
    impressions bigint not null,
    clicks bigint not null,
    leads_generated integer not null,
    conversions integer not null,
    created_at timestamptz not null default now(),
    unique (month, channel)
);

create index idx_marketing_month on marketing_campaigns(month);

-- ---------------------------------------------------------------------
-- 5. Finance records (monthly rollup)
-- ---------------------------------------------------------------------
create table finance_records (
    id uuid primary key default uuid_generate_v4(),
    month date not null unique,
    revenue numeric(14,2) not null,
    marketing_spend numeric(14,2) not null,
    cogs numeric(14,2) not null,
    gross_profit numeric(14,2) not null,
    other_opex numeric(14,2) not null,
    operating_profit numeric(14,2) not null,
    cash_flow numeric(14,2) not null,
    created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------
-- 6. CRM: accounts, contacts, deals, activity log
-- ---------------------------------------------------------------------
create table crm_accounts (
    id uuid primary key default uuid_generate_v4(),
    customer_id text references customers(customer_id) on delete set null, -- link to analytics customer, nullable (CRM can have prospects too)
    company_name text not null,
    region text,
    segment text,
    owner_employee_id uuid references employees(id) on delete set null,   -- account owner (sales rep)
    department_id uuid references departments(id) on delete set null,
    created_at timestamptz not null default now()
);

create table crm_contacts (
    id uuid primary key default uuid_generate_v4(),
    account_id uuid not null references crm_accounts(id) on delete cascade,
    full_name text not null,
    email text,
    phone text,
    job_title text,
    created_at timestamptz not null default now()
);

create type deal_stage as enum ('prospecting', 'qualified', 'proposal', 'negotiation', 'won', 'lost');

create table crm_deals (
    id uuid primary key default uuid_generate_v4(),
    account_id uuid not null references crm_accounts(id) on delete cascade,
    owner_employee_id uuid references employees(id) on delete set null,
    deal_name text not null,
    stage deal_stage not null default 'prospecting',
    value numeric(12,2),
    expected_close_date date,
    closed_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index idx_deals_account on crm_deals(account_id);
create index idx_deals_owner on crm_deals(owner_employee_id);
create index idx_deals_stage on crm_deals(stage);

create table crm_activities (
    id uuid primary key default uuid_generate_v4(),
    account_id uuid references crm_accounts(id) on delete cascade,
    deal_id uuid references crm_deals(id) on delete cascade,
    employee_id uuid references employees(id) on delete set null,
    activity_type text not null,            -- 'call', 'email', 'meeting', 'note'
    notes text,
    created_at timestamptz not null default now()
);

create index idx_activities_account on crm_activities(account_id);
create index idx_activities_deal on crm_activities(deal_id);

-- ---------------------------------------------------------------------
-- 7. Audit log (who changed what, when — used by Admin Portal)
-- ---------------------------------------------------------------------
create table audit_log (
    id uuid primary key default uuid_generate_v4(),
    employee_id uuid references employees(id) on delete set null,
    table_name text not null,
    record_id text not null,
    action text not null,                   -- 'insert', 'update', 'delete'
    old_data jsonb,
    new_data jsonb,
    created_at timestamptz not null default now()
);

create index idx_audit_table on audit_log(table_name);
create index idx_audit_employee on audit_log(employee_id);

-- Generic trigger function to write audit rows on CRM changes
create or replace function log_audit_event() returns trigger as $$
begin
    insert into audit_log (employee_id, table_name, record_id, action, old_data, new_data)
    values (
        coalesce((new).owner_employee_id, (old).owner_employee_id, null),
        tg_table_name,
        coalesce((new).id::text, (old).id::text),
        lower(tg_op),
        case when tg_op != 'INSERT' then to_jsonb(old) else null end,
        case when tg_op != 'DELETE' then to_jsonb(new) else null end
    );
    return coalesce(new, old);
end;
$$ language plpgsql security definer;

create trigger trg_audit_deals
after insert or update or delete on crm_deals
for each row execute function log_audit_event();

create trigger trg_audit_accounts
after insert or update or delete on crm_accounts
for each row execute function log_audit_event();

-- ---------------------------------------------------------------------
-- 8. Row Level Security (RBAC enforcement)
-- ---------------------------------------------------------------------
alter table employees enable row level security;
alter table departments enable row level security;
alter table crm_accounts enable row level security;
alter table crm_contacts enable row level security;
alter table crm_deals enable row level security;
alter table crm_activities enable row level security;
alter table audit_log enable row level security;
alter table sales_transactions enable row level security;
alter table marketing_campaigns enable row level security;
alter table finance_records enable row level security;
alter table customers enable row level security;

-- Helper: get current user's employee row
create or replace function current_employee() returns employees as $$
    select * from employees where auth_user_id = auth.uid() limit 1;
$$ language sql stable security definer;

-- Admins: full access to everything
create policy admin_full_access_employees on employees for all
    using ((select role from employees where auth_user_id = auth.uid()) = 'admin');

create policy admin_full_access_deals on crm_deals for all
    using ((select role from employees where auth_user_id = auth.uid()) = 'admin');

create policy admin_full_access_accounts on crm_accounts for all
    using ((select role from employees where auth_user_id = auth.uid()) = 'admin');

create policy admin_full_access_audit on audit_log for select
    using ((select role from employees where auth_user_id = auth.uid()) = 'admin');

-- Managers: see their own department's data (employees + deals + accounts)
create policy manager_department_employees on employees for select
    using (
        department_id = (select department_id from employees where auth_user_id = auth.uid())
        and (select role from employees where auth_user_id = auth.uid()) = 'manager'
    );

create policy manager_department_deals on crm_deals for select
    using (
        account_id in (
            select id from crm_accounts
            where department_id = (select department_id from employees where auth_user_id = auth.uid())
        )
        and (select role from employees where auth_user_id = auth.uid()) = 'manager'
    );

-- Employees: only their own owned records
create policy employee_own_deals on crm_deals for select
    using (owner_employee_id = (select id from employees where auth_user_id = auth.uid()));

create policy employee_own_accounts on crm_accounts for select
    using (owner_employee_id = (select id from employees where auth_user_id = auth.uid()));

create policy employee_own_activities on crm_activities for select
    using (employee_id = (select id from employees where auth_user_id = auth.uid()));

-- Analytics tables (sales/marketing/finance/customers): readable by any
-- authenticated employee — department-level filtering happens in the API
-- layer (step 3), since these tables aren't owned by a single employee.
create policy authenticated_read_sales on sales_transactions for select
    using (auth.role() = 'authenticated');

create policy authenticated_read_marketing on marketing_campaigns for select
    using (auth.role() = 'authenticated');

create policy authenticated_read_finance on finance_records for select
    using (auth.role() = 'authenticated');

create policy authenticated_read_customers on customers for select
    using (auth.role() = 'authenticated');

create policy authenticated_read_departments on departments for select
    using (auth.role() = 'authenticated');
