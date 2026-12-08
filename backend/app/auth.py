from fastapi import Header, HTTPException
from supabase_auth.errors import AuthApiError

from .db import sb


def _authenticated_user_id(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer ") or sb is None:
        return None
    token = authorization.split(" ", 1)[1]
    try:
        res = sb.auth.get_user(token)
    except AuthApiError:
        return None
    if not res or not res.user:
        return None
    return res.user.id


def optional_user(
    authorization: str | None = Header(default=None),
) -> str | None:
    return _authenticated_user_id(authorization)


def require_authenticated_user(authorization: str | None = Header(default=None)) -> str:
    uid = _authenticated_user_id(authorization)
    if not uid:
        raise HTTPException(status_code=401, detail="Please sign in.")
    return uid


def require_user(authorization: str | None = Header(default=None)) -> str:
    return require_authenticated_user(authorization)
