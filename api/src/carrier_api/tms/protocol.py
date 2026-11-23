"""Encode requests and strictly parse responses of the legacy TMS line protocol.

Faults are not signalled by the server, so the parser is the fault detector:
anything that is not exactly a well-formed reply raises TmsFault.
"""

import logging
import re
from collections.abc import Mapping
from typing import Literal

from carrier_api.tms.errors import TmsFault, server_error_for
from carrier_api.tms.schema import (
    FIELD_WIDTHS,
    OPTIONAL_FIELDS,
    REQUIRED_FIELDS,
    VALIDATORS,
    WIDTH_CHECKED_COMMANDS,
)

log = logging.getLogger(__name__)

Command = Literal["LOAD_QUERY", "LOAD_GET", "LOAD_BOOK", "DEBUG_ECHO"]
MAX_REQUEST_BYTES = 4096
_KEY = re.compile(r"[A-Z_]+")
_UNSAFE = re.compile(r"[|\r\n]")


def _check_safe(text: str, what: str) -> None:
    if _UNSAFE.search(text) or not text.isascii():
        raise ValueError(f"unsafe characters in {what}: {text!r}")


def encode_request(cmd: str, token: str, fields: Mapping[str, str]) -> bytes:
    """CMD:<cmd>|AUTH:<token>|K:V...\\r\\n — refuses anything that could break framing."""
    pairs = [("CMD", cmd), ("AUTH", token), *fields.items()]
    parts = []
    for key, value in pairs:
        _check_safe(key, "field name")
        _check_safe(value, f"value of {key}")
        if ":" in key:
            raise ValueError(f"field name may not contain ':': {key!r}")
        parts.append(f"{key}:{value}")
    line = ("|".join(parts) + "\r\n").encode("ascii")
    if len(line) > MAX_REQUEST_BYTES:
        raise ValueError(f"request is {len(line)} bytes; the TMS frame limit is {MAX_REQUEST_BYTES}")
    return line


def is_complete(buf: bytes) -> bool:
    """True once a CRLF-terminated line is END or starts with ERR|."""
    terminated = buf.split(b"\r\n")[:-1]
    return any(line == b"END" or line.startswith(b"ERR|") for line in terminated)


def _tokens(line: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for token in line.split("|"):
        key, sep, value = token.partition(":")
        if not sep or not _KEY.fullmatch(key):
            raise TmsFault("malformed", f"bad token {token!r}")
        if key in out:
            raise TmsFault("malformed", f"duplicate field {key}")
        out[key] = value
    return out


def _parse_error(line: str) -> None:
    fields = _tokens(line[len("ERR|"):])
    if "CODE" not in fields:
        raise TmsFault("malformed", f"error line without CODE: {line!r}")
    raise server_error_for(fields["CODE"].strip(), fields.get("MSG", "").strip())


def _parse_echo(line: str) -> dict[str, str]:
    if not line.startswith("ECHO|"):
        raise TmsFault("malformed", f"unexpected echo line {line!r}")
    fields = _tokens(line[len("ECHO|"):])
    fields.pop("AUTH", None)
    return fields


def _parse_record(cmd: str, line: str) -> dict[str, str]:
    raw = _tokens(line)
    required = REQUIRED_FIELDS[cmd]
    allowed = set(required) | set(OPTIONAL_FIELDS.get(cmd, ()))
    missing = [key for key in required if key not in raw]
    if missing:
        raise TmsFault("malformed", f"missing fields {missing}")
    record: dict[str, str] = {}
    for key, value in raw.items():
        if cmd in WIDTH_CHECKED_COMMANDS and key in FIELD_WIDTHS and len(value) != FIELD_WIDTHS[key]:
            raise TmsFault("malformed", f"{key} width {len(value)} != {FIELD_WIDTHS[key]}")
        stripped = value.rstrip(" ")
        validator = VALIDATORS.get(key)
        if validator is not None and not validator(stripped):
            raise TmsFault("malformed", f"invalid {key} value {stripped!r}")
        if key not in allowed:
            log.warning("TMS returned unknown field %s on %s; keeping it", key, cmd)
        record[key] = stripped
    return record


def parse_response(cmd: Command, raw: bytes) -> list[dict[str, str]]:
    """Parse one full reply. Raises TmsFault for partial/malformed, TmsServerError for ERR."""
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise TmsFault("malformed", "non-ASCII bytes") from exc
    if not text:
        raise TmsFault("partial", "empty reply")
    lines = text.split("\r\n")
    terminated, remainder = lines[:-1], lines[-1]

    if text.startswith("ERR|"):
        if not terminated:
            raise TmsFault("partial", "unterminated error line")
        _parse_error(terminated[0])

    records: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for index, line in enumerate(terminated):
        if line == "END":
            if remainder or any(terminated[index + 1:]):
                raise TmsFault("malformed", "data after END")
            return records
        if line.startswith("ERR|"):
            raise TmsFault("malformed", "error line after records")
        if cmd == "DEBUG_ECHO":
            records.append(_parse_echo(line))
            continue
        record = _parse_record(cmd, line)
        load_id = record.get("LOAD_ID")
        if load_id in seen_ids:
            raise TmsFault("malformed", f"duplicate record {load_id}")
        if load_id:
            seen_ids.add(load_id)
        records.append(record)
    raise TmsFault("partial", "no END terminator")
