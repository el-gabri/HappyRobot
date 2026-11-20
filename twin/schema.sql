-- Twin schema for HappyRobot Logistics inbound carrier sales.
-- Mirrors api/src/carrier_api/twin/columns.py (a test keeps them in sync).
-- Types are limited to Twin's supported set. Timestamps are stored as UTC.

create table if not exists carriers (
    mc_number text not null,
    dot_number int8,
    legal_name text,
    contact_email text,
    contact_phone text,
    contact_source text,
    status text not null default 'active',
    block_reason text,
    fmcsa_snapshot jsonb,
    last_verified_at timestamp,
    updated_by text,
    updated_at timestamp,
    primary key (mc_number)
);

create table if not exists calls (
    call_id text not null,
    environment text not null default 'production',
    status text,
    started_at timestamp,
    ended_at timestamp,
    mc_number text,
    dot_number int8,
    carrier_name text,
    fmcsa_status text,
    otp_status text,
    otp_channel text,
    lane_origin text,
    lane_destination text,
    equipment_type text,
    pickup_date text,
    loads_offered int4,
    offered_load_ids jsonb,
    load_id text,
    posted_rate int4,
    agreed_rate int4,
    ceiling_rate int4,
    counter_rounds int4,
    outcome text,
    booking_ref text,
    booking_status text,
    handoff_id text,
    sentiment text,
    summary text,
    tms_degraded boolean,
    run_url text,
    updated_at timestamp,
    primary key (call_id)
);

create table if not exists call_events (
    event_id uuid not null,
    call_id text not null,
    ts timestamp not null,
    type text not null,
    actor text,
    load_id text,
    amount int4,
    detail jsonb,
    primary key (event_id)
);

create table if not exists offers (
    offer_id uuid not null,
    call_id text not null,
    load_id text not null,
    round int4,
    carrier_ask int4,
    our_offer int4,
    decision text,
    posted_rate int4,
    ceiling_rate int4,
    ts timestamp,
    primary key (offer_id)
);

create table if not exists bookings (
    booking_id uuid not null,
    booking_ref text,
    call_id text not null,
    load_id text not null,
    mc_number text,
    agreed_rate int4,
    posted_rate int4,
    status text not null,
    tms_error text,
    created_at timestamp,
    confirmed_at timestamp,
    confirmed_by text,
    primary key (booking_id)
);

create table if not exists handoffs (
    handoff_id uuid not null,
    kind text not null,
    call_id text,
    load_id text,
    mc_number text,
    carrier_name text,
    agreed_rate int4,
    booking_ref text,
    status text not null default 'waiting',
    rep_name text,
    notes text,
    created_at timestamp,
    accepted_at timestamp,
    completed_at timestamp,
    primary key (handoff_id)
);

create table if not exists otp_challenges (
    challenge_id uuid not null,
    call_id text not null,
    mc_number text,
    channel text,
    destination_masked text,
    code_hash text,
    expires_at timestamp,
    attempts int4,
    status text,
    primary key (challenge_id)
);

create table if not exists tms_health (
    ts timestamp not null,
    requests int4,
    ok int4,
    timeouts int4,
    partials int4,
    malformed int4,
    server_errors int4,
    p50_ms int4,
    p95_ms int4,
    circuit_state text,
    board_size int4,
    board_age_s int4,
    primary key (ts)
);

create table if not exists negotiation_policy (
    policy_id text not null,
    round1_pct float8 not null,
    round2_pct float8 not null,
    round3_pct float8 not null,
    round_to int4 not null,
    updated_by text,
    updated_at timestamp,
    primary key (policy_id)
);

create table if not exists call_summaries (
    call_id text not null,
    summary text,
    sentiment text,
    objections text,
    classified_outcome text,
    completed_at timestamp,
    primary key (call_id)
);

-- Ops actions taken in the Carrier Desk app: who did what, to which record (Plan 3).
create table if not exists ops_audit (
    audit_id uuid not null,
    ts timestamp not null,
    actor text not null,
    action text not null,
    target text,
    detail jsonb,
    primary key (audit_id)
);

insert into negotiation_policy (policy_id, round1_pct, round2_pct, round3_pct, round_to, updated_by, updated_at)
values ('default', 0.40, 0.70, 0.90, 5, 'system', now())
on conflict do nothing;
