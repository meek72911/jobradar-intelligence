"""Lane A: caller authentication. Supabase JWT (HS256) in prod; dev-bypass only without secret."""

from __future__ import annotations

from typing import Optional

from fastapi import Header, HTTPException

from ..core.config import settings
from ..core.logging import log


def current_user_id(authorization: Optional[str] = Header(None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    token = authorization[len("Bearer ") :]
    secret = settings.supabase_jwt_secret
    if secret:
        import jwt

        try:
            payload = jwt.decode(
                token, secret, algorithms=["HS256"], options={"verify_aud": False}
            )
            sub = payload.get("sub")
            if not sub:
                raise ValueError("no sub")
            return sub
        except Exception:
            raise HTTPException(401, "invalid token")
    if token.startswith("dev:") and len(token) > 4:
        log.warning("auth dev-bypass in use — set SUPABASE_JWT_SECRET in prod")
        return token[len("dev:") :]
    raise HTTPException(401, "invalid token (dev mode expects Bearer dev:<user_id>)")


def require_user(path_user_id: str, token_user_id: str) -> str:
    if path_user_id != token_user_id:
        raise HTTPException(403, "cross-user access denied")
    return token_user_id
