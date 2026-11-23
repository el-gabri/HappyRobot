"""Normalization for spoken/LLM-relayed input, and spoken-friendly formatting.

Everything the voice agent passes in arrives as speech-to-text filtered through
an LLM, so inputs are forgiving here and strict everywhere downstream.
"""

import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_MC_PREFIX = re.compile(r"^\s*(?:m\.?\s*c\.?|#)\s*", re.IGNORECASE)
_MC_SEPARATORS = re.compile(r"[\s\-.]")
# No load pays a million dollars: anything above is a mishearing, and must not reach Decimal
# quantize (which raises on huge exponents) or Twin's int4 columns.
MAX_AMOUNT = Decimal(1_000_000)
_PROTOCOL_CHARS = re.compile(r"[|\r\n]")
_WHITESPACE = re.compile(r"\s+")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

STATES: dict[str, str] = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA",
    "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
    "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV", "new hampshire": "NH",
    "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC",
    "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN",
    "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}
_STATE_CODES = set(STATES.values())

EQUIPMENT_SYNONYMS: dict[str, str] = {
    "van": "DRY_VAN", "dry van": "DRY_VAN", "dryvan": "DRY_VAN",
    "reefer": "REEFER", "refrigerated": "REEFER", "refrigerated van": "REEFER",
    "flat": "FLATBED", "flatbed": "FLATBED", "flat bed": "FLATBED",
    "step deck": "STEP_DECK", "stepdeck": "STEP_DECK", "drop deck": "STEP_DECK",
    "power only": "POWER_ONLY", "poweronly": "POWER_ONLY",
}


def normalize_mc(raw: str) -> str:
    """'MC-133-655', 'M.C. 133655', '#133655', '0133655' -> '133655'. 1-8 digits or ValueError.

    Leading zeros are dropped so one carrier has one key (blocklist, contacts, OTP limits).
    """
    digits = _MC_SEPARATORS.sub("", _MC_PREFIX.sub("", raw or ""))
    if not re.fullmatch(r"\d+", digits):
        raise ValueError(f"invalid MC number: {raw!r}")
    digits = digits.lstrip("0")
    if not 1 <= len(digits) <= 8:
        raise ValueError(f"invalid MC number: {raw!r}")
    return digits


def parse_money(raw: str | int | float) -> int:
    """'$3,600', '3,600.00', 3600.0 -> 3600 (whole dollars, half up). Positive only."""
    if isinstance(raw, bool):
        raise ValueError("invalid amount")
    if isinstance(raw, (int, float)):
        text = str(raw)
    else:
        text = str(raw).strip().replace("$", "").replace(",", "").strip()
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid amount: {raw!r}") from exc
    if not value.is_finite() or value > MAX_AMOUNT:
        raise ValueError(f"invalid amount: {raw!r}")
    dollars = int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if dollars <= 0:
        raise ValueError(f"amount must be positive: {raw!r}")
    return dollars


def normalize_state(raw: str | None) -> str | None:
    """'Texas', ' tx ' -> 'TX'. Blank -> None. Unknown -> ValueError."""
    if raw is None or not raw.strip():
        return None
    key = _WHITESPACE.sub(" ", raw.strip()).casefold()
    if key.upper() in _STATE_CODES:
        return key.upper()
    if key in STATES:
        return STATES[key]
    raise ValueError(f"unknown state: {raw!r}")


def normalize_equipment(raw: str) -> str:
    """Spoken equipment ('reefer', 'drop deck', 'Dry-Van') -> TMS EQTYPE."""
    key = _WHITESPACE.sub(" ", (raw or "").replace("-", " ").replace("_", " ")).strip().casefold()
    if key in EQUIPMENT_SYNONYMS:
        return EQUIPMENT_SYNONYMS[key]
    raise ValueError(f"unknown equipment type: {raw!r}")


def clean_text(raw: str | None, max_len: int) -> str | None:
    """Remove TMS protocol characters, collapse whitespace, cap length. Empty -> None."""
    if raw is None:
        return None
    text = _WHITESPACE.sub(" ", _PROTOCOL_CHARS.sub(" ", raw)).strip()[:max_len].strip()
    return text or None


def normalize_city(raw: str | None) -> str | None:
    return clean_text(raw, 30)


def _city_key(text: str) -> str:
    tokens = text.casefold().replace(".", " ").replace(",", " ").split()
    return " ".join("st" if token == "saint" else token for token in tokens)


def city_match_score(query: str, city: str) -> int:
    """2 = same city, 1 = load city starts with the query ('miami' ~ 'Miami Gardens'), 0 = no."""
    q, c = _city_key(query or ""), _city_key(city or "")
    if not q or not c:
        return 0
    if q == c:
        return 2
    if c.startswith(q):
        return 1
    return 0


def mask_email(email: str) -> str:
    local, at, domain = (email or "").partition("@")
    if not at or not local or not domain:
        return "***"
    return f"{local[0]}***@{domain}"


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 4:
        return "on file"
    return f"ending in {digits[-4:]}"


def parse_pickup_date(raw: str | None, today: date) -> date | None:
    """ISO 'YYYY-MM-DD'. Past dates -> None (meaning 'soonest'). Anything else -> ValueError."""
    if raw is None or not str(raw).strip():
        return None
    text = str(raw).strip()
    if not _ISO_DATE.match(text):
        raise ValueError(f"pickup date must be YYYY-MM-DD: {raw!r}")
    value = date.fromisoformat(text)
    return None if value < today else value


def spoken_when(dt: datetime) -> str:
    """'Wednesday, November 25 at 3:56 PM' (no platform-specific strftime flags)."""
    hour12 = dt.hour % 12 or 12
    meridiem = "AM" if dt.hour < 12 else "PM"
    return f"{dt:%A}, {dt:%B} {dt.day} at {hour12}:{dt:%M} {meridiem}"


def spoken_money(amount: int) -> str:
    return f"${amount:,}"
