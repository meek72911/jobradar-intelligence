"""Self-repair slice: diagnose failures, propose selector fixes, gate activation.

- diagnose(): classify into TRANSIENT/PARSER/VALIDATION/ACCESS/AUTH/UNKNOWN.
- propose_fix(): adaptive.propose_selectors per missing field; proposal only,
  NEVER writes config. needs_human when confidence < 0.6 or AUTH/ACCESS.
- accept_proposal(): activate only on golden all-pass AND confidence >= 0.8.
Stdlib only (plus app.acquisition.adaptive).
"""

from __future__ import annotations

import re
from typing import Any, Optional

from app.acquisition.adaptive import propose_selectors

_AUTH_SIGNALS = (
    "401",
    "unauthorized",
    "unauthenticated",
    "login required",
    "please log in",
    "please login",
    "invalid token",
    "expired token",
    "authentication failed",
    "auth failed",
    "not authenticated",
    "credentials",
    "session expired",
)
_ACCESS_SIGNALS = (
    "403",
    "forbidden",
    "access denied",
    "blocked",
    "captcha",
    "cloudflare",
    "challenge",
    "paywall",
    "robots",
    "ip ban",
    "banned",
    "permission denied",
    "not permitted",
)
_TRANSIENT_SIGNALS = (
    "429",
    "rate limit",
    "rate-limit",
    "too many requests",
    "timeout",
    "timed out",
    "temporarily",
    "try again",
    "502",
    "503",
    "504",
    "bad gateway",
    "service unavailable",
    "gateway timeout",
    "connection reset",
    "connection refused",
    "network",
    "econn",
    "socket",
    "dns",
    "unreachable",
)
_VALIDATION_SIGNALS = (
    "validat",
    "schema",
    "pydantic",
    "required field",
    "missing required",
    "missing field",
    "type mismatch",
    "value error",
    "type error",
)
_PARSER_SIGNALS = (
    "parse",
    "selector",
    "xpath",
    "extract",
    "no such element",
    "element not found",
    "not found",
    "empty result",
    "layout changed",
    "markup",
    "stale element",
    "unexpected html",
    "json decode",
    "decode error",
)


def _failure_text(failure: Any) -> str:
    if failure is None:
        return ""
    if isinstance(failure, BaseException):
        return str(failure)
    if isinstance(failure, dict):
        bits = []
        for key in (
            "error",
            "message",
            "text",
            "detail",
            "reason",
            "status",
            "status_code",
            "code",
        ):
            if failure.get(key) not in (None, ""):
                bits.append(str(failure[key]))
        return " ".join(bits)
    return str(failure)


def diagnose(
    failure: Any,
    expected_schema: Optional[Any] = None,
    current_strategy: Optional[Any] = None,
    profile: Optional[Any] = None,
) -> dict[str, Any]:
    """Classify a failure; always returns at least {'kind': ...}."""
    text = _failure_text(failure)
    lowered = text.lower()
    if any(sig in lowered for sig in _AUTH_SIGNALS):
        kind = "AUTH"
    elif any(sig in lowered for sig in _ACCESS_SIGNALS):
        kind = "ACCESS"
    elif any(sig in lowered for sig in _TRANSIENT_SIGNALS):
        kind = "TRANSIENT"
    elif any(sig in lowered for sig in _VALIDATION_SIGNALS):
        kind = "VALIDATION"
    elif any(sig in lowered for sig in _PARSER_SIGNALS):
        kind = "PARSER"
    else:
        kind = "UNKNOWN"
    missing: list[str] = []
    try:
        fields = list(expected_schema or []) if expected_schema else []
    except TypeError:
        fields = []
    if fields:
        lowered_fields = {str(f).lower(): str(f) for f in fields}
        m = re.search(r"missing[^:]*:\s*([A-Za-z_,\s]+)", lowered)
        if m:
            for token in re.split(r"[,\s]+", m.group(1)):
                if token in lowered_fields and lowered_fields[token] not in missing:
                    missing.append(lowered_fields[token])
    return {
        "kind": kind,
        "detail": text[:500],
        "retryable": kind == "TRANSIENT",
        "missing": missing,
        "strategy": current_strategy,
    }


def propose_fix(
    diagnosis: dict[str, Any],
    blocks: list[dict[str, Any]],
    schema_fields: list[str],
) -> dict[str, Any]:
    """Propose selector fixes for missing fields. Never writes config."""
    diagnosis = diagnosis or {}
    kind = diagnosis.get("kind", "UNKNOWN")
    missing = list(diagnosis.get("missing") or []) or list(schema_fields or [])
    proposals: list[dict[str, Any]] = []
    for field in missing:
        candidates = propose_selectors(blocks or [], field)
        if candidates:
            top = candidates[0]
            try:
                conf = float(top.get("confidence", 0.0))
            except (TypeError, ValueError):
                conf = 0.0
            proposals.append(
                {
                    "field": field,
                    "selector": top.get("selector", ""),
                    "value": top.get("value", ""),
                    "confidence": round(conf, 3),
                }
            )
        else:
            proposals.append(
                {"field": field, "selector": "", "value": "", "confidence": 0.0}
            )
    confidence = round(min(p["confidence"] for p in proposals), 3) if proposals else 0.0
    needs_human = bool(kind in ("AUTH", "ACCESS") or confidence < 0.6 or not proposals)
    return {
        "proposals": proposals,
        "needs_human": needs_human,
        "confidence": confidence,
        "kind": kind,
    }


def _golden_passed(item: Any) -> bool:
    if isinstance(item, bool):
        return item
    if isinstance(item, dict):
        for key in ("ok", "pass", "passed", "success"):
            if key in item:
                return bool(item[key])
        return False
    return bool(item)


def accept_proposal(
    proposal: dict[str, Any], golden_results: list[Any]
) -> dict[str, Any]:
    """Activate only if goldens all-pass AND confidence >= 0.8."""
    proposal = proposal or {}
    try:
        confidence = float(proposal.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    results = list(golden_results or [])
    all_pass = bool(results) and all(_golden_passed(r) for r in results)
    version = proposal.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        version = None
    if all_pass and confidence >= 0.8:
        return {"activate": True, "version": version}
    return {"activate": False, "version": None}
