// Rows as the Twin REST API returns them. Timestamps arrive as zone-less UTC strings
// ("2026-11-20 14:01:51.804691"), int8 columns as strings, jsonb as parsed JSON.

/** The only tables the app reads or writes. otp_challenges is deliberately absent. */
export const TABLES = [
  "calls",
  "call_events",
  "offers",
  "bookings",
  "handoffs",
  "carriers",
  "tms_health",
  "negotiation_policy",
  "call_summaries",
  "ops_audit",
] as const;

export type Table = (typeof TABLES)[number];

export type Env = "production" | "development" | "staging";

export type CallRow = {
  call_id: string;
  environment: Env;
  status: string | null;
  started_at: string | null;
  ended_at: string | null;
  mc_number: string | null;
  dot_number: string | null;
  carrier_name: string | null;
  fmcsa_status: string | null;
  otp_status: string | null;
  otp_channel: string | null;
  lane_origin: string | null;
  lane_destination: string | null;
  equipment_type: string | null;
  pickup_date: string | null;
  loads_offered: number | null;
  offered_load_ids: string[] | null;
  load_id: string | null;
  posted_rate: number | null;
  agreed_rate: number | null;
  ceiling_rate: number | null;
  counter_rounds: number | null;
  outcome: string | null;
  booking_ref: string | null;
  booking_status: string | null;
  handoff_id: string | null;
  sentiment: string | null;
  summary: string | null;
  tms_degraded: boolean | null;
  run_url: string | null;
  updated_at: string | null;
};

export type EventRow = {
  event_id: string;
  call_id: string;
  ts: string;
  type: string;
  actor: string | null;
  load_id: string | null;
  amount: number | null;
  detail: Record<string, unknown> | null;
};

export type OfferRow = {
  offer_id: string;
  call_id: string;
  load_id: string;
  round: number | null;
  carrier_ask: number | null;
  our_offer: number | null;
  decision: string | null;
  posted_rate: number | null;
  ceiling_rate: number | null;
  ts: string | null;
};

export type BookingRow = {
  booking_id: string;
  booking_ref: string | null;
  call_id: string;
  load_id: string;
  mc_number: string | null;
  agreed_rate: number | null;
  posted_rate: number | null;
  status: string;
  tms_error: string | null;
  created_at: string | null;
  confirmed_at: string | null;
  confirmed_by: string | null;
};

export type HandoffStatus = "waiting" | "accepted" | "completed" | "cancelled";

export type HandoffRow = {
  handoff_id: string;
  kind: "booking_confirmation" | "callback" | "verification_needed";
  call_id: string | null;
  load_id: string | null;
  mc_number: string | null;
  carrier_name: string | null;
  agreed_rate: number | null;
  booking_ref: string | null;
  status: HandoffStatus;
  rep_name: string | null;
  notes: string | null;
  created_at: string | null;
  accepted_at: string | null;
  completed_at: string | null;
};

export type CarrierRow = {
  mc_number: string;
  dot_number: string | null;
  legal_name: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  contact_source: "ops_verified" | "fmcsa_census" | null;
  status: "active" | "blocked";
  block_reason: string | null;
  fmcsa_snapshot: Record<string, unknown> | null;
  last_verified_at: string | null;
  updated_by: string | null;
  updated_at: string | null;
};

export type TmsHealthRow = {
  ts: string;
  requests: number | null;
  ok: number | null;
  timeouts: number | null;
  partials: number | null;
  malformed: number | null;
  server_errors: number | null;
  p50_ms: number | null;
  p95_ms: number | null;
  circuit_state: string | null;
  board_size: number | null;
  board_age_s: number | null;
};

/** The TMS as the Carrier Sales API sees it (from its admin health), as the pages show it. */
export type TmsState = { circuit: string; maintenance: string | null; boardSize: number; boardAgeS: number | null };

export type PolicyRow = {
  policy_id: string;
  round1_pct: number;
  round2_pct: number;
  round3_pct: number;
  round_to: number;
  updated_by: string | null;
  updated_at: string | null;
};

export type SummaryRow = {
  call_id: string;
  summary: string | null;
  sentiment: string | null;
  objections: string | null;
  classified_outcome: string | null;
  completed_at: string | null;
};

export type AuditRow = {
  audit_id: string;
  ts: string;
  actor: string;
  action: string;
  target: string | null;
  detail: Record<string, unknown> | null;
};
