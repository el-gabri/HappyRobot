"""The Twin tables and their columns — single source of truth, mirrored by twin/schema.sql."""

TABLES: dict[str, tuple[str, ...]] = {
    "carriers": (
        "mc_number", "dot_number", "legal_name", "contact_email", "contact_phone", "contact_source",
        "status", "block_reason", "fmcsa_snapshot", "last_verified_at", "updated_by", "updated_at",
    ),
    "calls": (
        "call_id", "environment", "status", "started_at", "ended_at", "mc_number", "dot_number",
        "carrier_name", "fmcsa_status", "otp_status", "otp_channel", "lane_origin", "lane_destination",
        "equipment_type", "pickup_date", "loads_offered", "offered_load_ids", "load_id", "posted_rate",
        "agreed_rate", "ceiling_rate", "counter_rounds", "outcome", "booking_ref", "booking_status",
        "handoff_id", "sentiment", "summary", "tms_degraded", "run_url", "updated_at",
    ),
    "call_events": ("event_id", "call_id", "ts", "type", "actor", "load_id", "amount", "detail"),
    "offers": (
        "offer_id", "call_id", "load_id", "round", "carrier_ask", "our_offer", "decision",
        "posted_rate", "ceiling_rate", "ts",
    ),
    "bookings": (
        "booking_id", "booking_ref", "call_id", "load_id", "mc_number", "agreed_rate", "posted_rate",
        "status", "tms_error", "created_at", "confirmed_at", "confirmed_by",
    ),
    "handoffs": (
        "handoff_id", "kind", "call_id", "load_id", "mc_number", "carrier_name", "agreed_rate",
        "booking_ref", "status", "rep_name", "notes", "created_at", "accepted_at", "completed_at",
    ),
    "otp_challenges": (
        "challenge_id", "call_id", "mc_number", "channel", "destination_masked", "code_hash",
        "expires_at", "attempts", "status",
    ),
    "tms_health": (
        "ts", "requests", "ok", "timeouts", "partials", "malformed", "server_errors", "p50_ms",
        "p95_ms", "circuit_state", "board_size", "board_age_s",
    ),
    "negotiation_policy": (
        "policy_id", "round1_pct", "round2_pct", "round3_pct", "round_to", "updated_by", "updated_at",
    ),
    "call_summaries": ("call_id", "summary", "sentiment", "objections", "classified_outcome", "completed_at"),
}

# Tables only the ops App (Carrier Desk) writes. twin/schema.sql creates them and the schema check
# covers them, but they stay out of TABLES, so the API's own writer can never touch them.
APP_TABLES: dict[str, tuple[str, ...]] = {
    "ops_audit": ("audit_id", "ts", "actor", "action", "target", "detail"),
}
