"""Lane A: caller authentication. Supabase JWT in prod; dev-bypass only without secret.

Supabase issues ES256 (JWKS) tokens on current projects and HS256 legacy tokens
on older ones — both accepted, with issuer pinned to THIS project so no other
Supabase project's token can ever authenticate here."""

from __future__ import annotations

from typing import Optional

from fastapi import Header, HTTPException

from ..core.config import settings
from ..core.logging import log

_jwks_client = None


def _verify_es256(token: str) -> str:
    import jwt

    global _jwks_client
    if _jwks_client is None:
        _jwks_client = jwt.PyJWKClient(
            f"{settings.supabase_url}/auth/v1/.well-known/jwks.json"
        )
    key = _jwks_client.get_signing_key_from_jwt(token).key
    payload = jwt.decode(
        token,
        key,
        algorithms=["ES256"],
        issuer=f"{settings.supabase_url}/auth/v1",
        options={"verify_aud": False},
    )
    sub = payload.get("sub")
    if not sub:
        raise ValueError("no sub")
    return sub


def _verify_hs256(token: str, secret: str) -> str:
    import jwt

    payload = jwt.decode(
        token, secret, algorithms=["HS256"], options={"verify_aud": False}
    )
    if payload.get("iss") != f"{settings.supabase_url}/auth/v1":
        raise ValueError("foreign issuer")
    sub = payload.get("sub")
    if not sub:
        raise ValueError("no sub")
    return sub


def current_user_id(authorization: Optional[str] = Header(None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    token = authorization[len("Bearer ") :]
    secret = settings.supabase_jwt_secret
    if secret:
        # Legacy HS256 first (no network), then current ES256 via JWKS.
        verifiers = (
            lambda: _verify_hs256(token, secret),
            lambda: _verify_es256(token),
        )
        last_error: Exception | None = None
        for verify in verifiers:
            try:
                return verify()
            except HTTPException:
                raise
            except Exception as e:
                last_error = e
        log.debug(f"token rejected by all verifiers: {type(last_error).__name__}")
        raise HTTPException(401, "invalid token")
    if token.startswith("dev:") and len(token) > 4:
        log.warning("auth dev-bypass in use — set SUPABASE_JWT_SECRET in prod")
        return token[len("dev:") :]
    raise HTTPException(401, "invalid token (dev mode expects Bearer dev:<user_id>)")


def require_user(path_user_id: str, token_user_id: str) -> str:
    if path_user_id != token_user_id:
        raise HTTPException(403, "cross-user access denied")
    return token_user_id
