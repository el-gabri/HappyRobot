"""Expected Twin columns, spelled out independently of carrier_api.twin.columns."""

TMS_HEALTH_COLUMNS = (
    "ts", "requests", "ok", "timeouts", "partials", "malformed", "server_errors", "p50_ms", "p95_ms",
    "circuit_state", "board_size", "board_age_s",
)
