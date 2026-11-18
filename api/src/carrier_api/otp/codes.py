"""Code generation and keyed hashing. Plain codes are never stored."""

import hashlib
import hmac
import secrets


def generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(secret: bytes, call_id: str, mc: str, code: str) -> str:
    """HMAC binds the code to this call and this MC, so it is useless anywhere else."""
    return hmac.new(secret, f"{call_id}|{mc}|{code}".encode(), hashlib.sha256).hexdigest()
