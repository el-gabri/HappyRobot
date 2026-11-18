"""Bearer-key authentication. Every route uses one of these dependencies."""

import hmac
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import Request

from carrier_api.errors import AuthError, ErrorCode

Scope = Literal["workflow", "admin"]


def _bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        return None
    return token


def _matches(token: str, keys: list[str]) -> bool:
    # Compare against every key (no early exit) so timing doesn't reveal which matched.
    matched = False
    for key in keys:
        if hmac.compare_digest(token.encode(), key.encode()):
            matched = True
    return matched


def _require(scope: Scope) -> Callable[[Request], Awaitable[None]]:
    async def dependency(request: Request) -> None:
        settings = request.app.state.settings
        allowed = settings.workflow_api_keys if scope == "workflow" else settings.admin_api_keys
        other = settings.admin_api_keys if scope == "workflow" else settings.workflow_api_keys
        token = _bearer_token(request)
        if token is None:
            raise AuthError(ErrorCode.UNAUTHORIZED, 401, "missing bearer token")
        if _matches(token, allowed):
            return
        if _matches(token, other):
            raise AuthError(ErrorCode.FORBIDDEN, 403, "this key is not allowed on this route")
        raise AuthError(ErrorCode.UNAUTHORIZED, 401, "invalid bearer token")

    return dependency


require_workflow = _require("workflow")
require_admin = _require("admin")
