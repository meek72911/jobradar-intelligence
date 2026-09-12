"""Centralized policy engine: ordered first-match-wins rules + audit row builder.

Pure + deterministic. No supabase imports here; callers insert the row.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

DECISIONS = ("ALLOW", "DENY", "HUMAN")

# Rule = dict {name, when: callable(ctx)->bool, decision, reason}.
Rule = dict


def _get(ctx: dict[str, Any], key: str, default: Any) -> Any:
    val = ctx.get(key, default)
    return default if val is None else val


def _submitted_today(ctx: dict[str, Any]) -> float:
    return _get(ctx, "submitted_today", 0)


def _max_per_day(ctx: dict[str, Any]) -> float:
    return _get(ctx, "max_per_day", 10)


def _score(ctx: dict[str, Any]) -> float:
    return _get(ctx, "score", 100)


def _min_score(ctx: dict[str, Any]) -> float:
    return _get(ctx, "min_score", 0)


def _company(ctx: dict[str, Any]) -> Any:
    for k in ("company", "company_name", "employer"):
        if ctx.get(k) is not None:
            return ctx.get(k)
    return ""


def _role(ctx: dict[str, Any]) -> Any:
    for k in ("role", "title", "role_name"):
        if ctx.get(k) is not None:
            return ctx.get(k)
    return ""


def _excluded_companies(ctx: dict[str, Any]) -> list:
    return _get(ctx, "excluded_companies", []) or []


def _excluded_roles(ctx: dict[str, Any]) -> list:
    for k in ("excluded_roles", "excluded_titles"):
        v = ctx.get(k)
        if v:
            return v
    return []


class PolicyEngine:
    """Evaluate ordered rules; first match wins, else default ALLOW."""

    def __init__(self, rules: Optional[list[Rule]] = None) -> None:
        self.rules: list[Rule] = list(rules or [])

    def evaluate(
        self, action: str, ctx: Optional[dict[str, Any]] = None
    ) -> dict[str, str]:
        context = dict(ctx or {})
        if "action" not in context:
            context["action"] = action
        for rule in self.rules:
            try:
                hit = bool(rule["when"](context))
            except Exception:
                hit = False
            if hit:
                return {
                    "decision": rule["decision"],
                    "rule": rule["name"],
                    "reason": rule["reason"],
                }
        return {
            "decision": "ALLOW",
            "rule": "default-allow",
            "reason": "no policy matched",
        }


def default_rules() -> list[Rule]:
    """Ordered defaults. All thresholds come from ctx via .get with safe permissive defaults."""
    return [
        {
            "name": "approval_gate",
            "when": lambda ctx: ctx.get("approval_state", "approved") != "approved",
            "decision": "HUMAN",
            "reason": "approval required",
        },
        {
            "name": "auto_submit_disabled",
            "when": lambda ctx: ctx.get("auto") is True,
            "decision": "DENY",
            "reason": "auto-submit is kill-listed",
        },
        {
            "name": "daily_cap",
            "when": lambda ctx: _submitted_today(ctx) >= _max_per_day(ctx),
            "decision": "DENY",
            "reason": "daily cap reached",
        },
        {
            "name": "min_score",
            "when": lambda ctx: _score(ctx) < _min_score(ctx),
            "decision": "DENY",
            "reason": "below threshold",
        },
        {
            "name": "excluded_companies",
            "when": lambda ctx: _company(ctx) in _excluded_companies(ctx),
            "decision": "DENY",
            "reason": "company is excluded",
        },
        {
            "name": "excluded_roles",
            "when": lambda ctx: _role(ctx) in _excluded_roles(ctx),
            "decision": "DENY",
            "reason": "role is excluded",
        },
    ]


def decide_and_log(
    action: str, ctx: Optional[dict[str, Any]] = None
) -> tuple[dict[str, str], dict[str, str]]:
    """Evaluate with default rules; return (decision, policy_decisions row).

    Row keys: user_id, action, decision, reason, graph, node. No DB I/O here.
    """
    context = dict(ctx or {})
    engine = PolicyEngine(default_rules())
    decision = engine.evaluate(action, context)
    row = {
        "user_id": str(_get(context, "user_id", "")),
        "action": action,
        "decision": decision["decision"],
        "reason": decision["reason"],
        "graph": str(_get(context, "graph", "")),
        "node": str(_get(context, "node", "")),
    }
    return decision, row


# Re-export for integrators that prefer typing names.
FilterFn = Callable[[dict[str, Any]], bool]
