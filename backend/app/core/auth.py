"""Caller authentication with Supabase JWTs or an unconfigured local backend.

Supabase issues ES256 (JWKS) tokens on current projects and HS256 legacy tokens
on older ones — both accepted, with issuer pinned to THIS project so no other
Supabase project's token can ever authenticate here."""

from __future__ import annotations

from functools import lru_cache
from typing import Optional

import jwt
from fastapi import Header, HTTPException

from ..core.config import settings
from ..core.logging import log


@lru_cache(maxsize=1)
def _jwks_client(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json")


def _verify_es256(token: str, issuer: str) -> str:
    key = _jwks_client(issuer).get_signing_key_from_jwt(token).key
    payload = jwt.decode(
        token,
        key,
        algorithms=["ES256"],
        issuer=issuer,
        options={"verify_aud": False},
    )
    sub = payload.get("sub")
    if not sub:
        raise ValueError("no sub")
    return sub


def _verify_hs256(token: str, secret: str, issuer: str) -> str:
    payload = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        issuer=issuer,
        options={"verify_aud": False},
    )
    sub = payload.get("sub")
    if not sub:
        raise ValueError("no sub")
    return sub


def current_user_id(authorization: Optional[str] = Header(None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "missing bearer token")
    token = authorization[len("Bearer ") :]
    secret = settings.supabase_jwt_secret
    url = settings.supabase_url.rstrip("/")
    if not (settings.supabase_url or settings.supabase_service_key or secret):
        if token.startswith("dev:") and len(token) > 4:
            log.warning("auth dev-bypass in use on an unconfigured backend")
            return token[len("dev:") :]
        raise HTTPException(
            401, "invalid token (dev mode expects Bearer dev:<user_id>)"
        )
    if not url:
        raise HTTPException(401, "invalid token")

    issuer = f"{url}/auth/v1"
    try:
        # Use the unverified header only to select a fixed verifier and key type.
        algorithm = jwt.get_unverified_header(token).get("alg")
        if algorithm == "HS256" and secret:
            return _verify_hs256(token, secret, issuer)
        if algorithm == "ES256":
            return _verify_es256(token, issuer)
    except (jwt.PyJWTError, ValueError) as error:
        log.debug(f"token rejected: {type(error).__name__}")
    raise HTTPException(401, "invalid token")


def require_user(path_user_id: str, token_user_id: str) -> str:
    if path_user_id != token_user_id:
        raise HTTPException(403, "cross-user access denied")
    return token_user_id
