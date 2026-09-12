"""Capability registry: which agents may call which tools. Pure, no supabase."""

from __future__ import annotations

from typing import Optional

TOOLS: dict[str, dict] = {
    "search_jobs": {
        "agents": ["researcher"],
        "side_effects": False,
        "idempotent": True,
        "timeout_s": 30,
    },
    "read_posting": {
        "agents": ["researcher", "preparer", "browser"],
        "side_effects": False,
        "idempotent": True,
        "timeout_s": 20,
    },
    "normalize_job": {
        "agents": ["researcher", "preparer"],
        "side_effects": False,
        "idempotent": True,
        "timeout_s": 20,
    },
    "score_job": {
        "agents": ["researcher"],
        "side_effects": False,
        "idempotent": True,
        "timeout_s": 20,
    },
    "tailor_resume": {
        "agents": ["preparer"],
        "side_effects": False,
        "idempotent": False,
        "timeout_s": 60,
    },
    "generate_cover": {
        "agents": ["preparer"],
        "side_effects": False,
        "idempotent": False,
        "timeout_s": 60,
    },
    "answer_question": {
        "agents": ["preparer"],
        "side_effects": False,
        "idempotent": False,
        "timeout_s": 30,
    },
    "open_page": {
        "agents": ["browser"],
        "side_effects": False,
        "idempotent": True,
        "timeout_s": 30,
    },
    "fill_fields": {
        "agents": ["browser"],
        "side_effects": True,
        "idempotent": True,
        "timeout_s": 30,
    },
    "upload_document": {
        "agents": ["browser"],
        "side_effects": True,
        "idempotent": False,
        "timeout_s": 60,
    },
    "submit_application": {
        "agents": ["browser"],
        "side_effects": True,
        "idempotent": False,
        "timeout_s": 60,
        "requires_policy": ["approval_gate"],
    },
    "update_status": {
        "agents": ["tracker"],
        "side_effects": True,
        "idempotent": True,
        "timeout_s": 15,
    },
    "read_inbox": {
        "agents": ["tracker"],
        "side_effects": False,
        "idempotent": True,
        "timeout_s": 20,
    },
}


def check(agent: str, tool: str) -> tuple[bool, str]:
    """Allow-list check. Returns (ok, reason). Policy gates are advisory here."""
    spec = TOOLS.get(tool)
    if spec is None:
        return False, f"unknown tool: {tool}"
    allowed = spec.get("agents") or []
    if agent not in allowed:
        return False, f"agent '{agent}' not allowed for tool '{tool}'"
    req = spec.get("requires_policy") or []
    if req:
        return True, "allowed; requires policy: {}".format(",".join(req))
    return True, "allowed"


def record_call(
    agent: str,
    tool: str,
    *,
    user_id: str,
    run_id: Optional[str] = None,
    workflow: str = "",
    decision: str = "",
) -> dict:
    """Build a tool_calls-shaped row dict. No DB I/O, no supabase import."""
    return {
        "user_id": user_id,
        "run_id": run_id,
        "agent": agent,
        "tool": tool,
        "workflow": workflow,
        "decision": decision,
    }
