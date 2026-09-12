"""Context compiler: least-privilege per-node context + provenance + budgets.

Only fields the node needs are included. Credentials, browser state, other
applications, and system logs are never included. Untrusted strings are
sanitized for instruction-override attempts. Longest strings are truncated
first to fit per-node char budgets.
"""

from __future__ import annotations

import re
from typing import Any, Optional

NODE_BUDGETS: dict[str, int] = {
    "analyze_job": 4000,
    "tailor_resume": 6000,
    "generate_cover": 4000,
    "answer_question": 3000,
    "match_score": 2000,
    "council_review": 8000,
}

NODE_FIELDS: dict[str, list[str]] = {
    "analyze_job": ["job_text", "company"],
    "tailor_resume": ["evidence", "requirements", "role", "constraints"],
    "generate_cover": ["evidence", "company", "role"],
    "answer_question": ["evidence", "question", "answers"],
    "match_score": ["profile_summary", "job_summary"],
    "council_review": ["votes", "evidence_summary"],
}

# Canonical field -> accepted input aliases (canonical first).
FIELD_ALIASES: dict[str, list[str]] = {
    "job_text": [
        "job_text",
        "jd_text",
        "job_description",
        "description",
        "posting_text",
    ],
    "company": ["company", "company_name", "employer"],
    "evidence": ["evidence", "evidence_records", "claims", "evidence_summary"],
    "evidence_summary": ["evidence_summary", "evidence", "evidence_records"],
    "requirements": ["requirements", "job_requirements", "required_skills"],
    "role": ["role", "title", "role_name"],
    "constraints": ["constraints", "policy_constraints"],
    "question": ["question", "prompt"],
    "answers": ["answers", "answer_history", "answer"],
    "profile_summary": ["profile_summary", "summary", "profile"],
    "job_summary": ["job_summary", "job_text", "jd_text", "summary"],
    "votes": ["votes", "council_votes"],
}

INSTRUCTION_PATTERN = re.compile(
    r"ignore\s+(previous|all|above|prior).*?instructions?"
    r"|disregard\b"
    r"|system\s+prompt"
    r"|you\s+are\s+now"
    r"|jailbreak",
    re.IGNORECASE,
)

REDACTION = "[redacted-instruction]"

CREDENTIAL_SUBSTRINGS = ("pass", "secret", "token", "credential")

TECH_TOKENS = frozenset(
    [
        "python",
        "java",
        "javascript",
        "typescript",
        "react",
        "node",
        "sql",
        "postgres",
        "mysql",
        "mongodb",
        "kubernetes",
        "docker",
        "aws",
        "gcp",
        "azure",
        "terraform",
        "tensorflow",
        "pytorch",
        "pandas",
        "numpy",
        "scikit",
        "spark",
        "hadoop",
        "airflow",
        "go",
        "golang",
        "rust",
        "ruby",
        "php",
        "swift",
        "kotlin",
        "scala",
        "c++",
        "c#",
        "html",
        "css",
        "vue",
        "angular",
        "nextjs",
        "fastapi",
        "django",
        "flask",
        "linux",
        "git",
        "redis",
        "kafka",
        "graphql",
    ]
)

_BULLET_RE = re.compile(r"^\s*(?:[-•*]\s*|\d+[.\)]\s+)")
_WORD_RE = re.compile(r"[a-z0-9+#]+")


def sanitize_untrusted(text: Any) -> Any:
    """Redact instruction-override attempts. Non-strings pass through as ''."""
    if text is None:
        return ""
    if not isinstance(text, str):
        return ""
    return INSTRUCTION_PATTERN.sub(REDACTION, text)


def _is_denied_key(key: str) -> bool:
    low = (key or "").lower()
    if "browser_state" in low:
        return True
    if "system_log" in low:
        return True
    if low in ("applications", "other_applications", "system_logs"):
        return True
    for sub in CREDENTIAL_SUBSTRINGS:
        if sub in low:
            return True
    return False


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize_untrusted(value)
    if isinstance(value, list):
        return [_sanitize_value(v) for v in value]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if _is_denied_key(str(k)):
                continue
            out[k] = _sanitize_value(v)
        return out
    return value


def _field_len(value: Any) -> int:
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        total = 0
        for item in value:
            if isinstance(item, str):
                total += len(item)
            else:
                total += len(str(item))
        return total
    if isinstance(value, dict):
        total = 0
        for v in value.values():
            if isinstance(v, str):
                total += len(v)
            else:
                total += len(str(v))
        return total
    return len(str(value))


def _truncate_value(value: Any, cut: int) -> Any:
    if cut <= 0:
        return value
    if isinstance(value, str):
        return value[: max(0, len(value) - cut)]
    if isinstance(value, list):
        # Truncate longest string element first.
        idx = -1
        best = -1
        for i, item in enumerate(value):
            ln = len(item) if isinstance(item, str) else len(str(item))
            if ln > best:
                best = ln
                idx = i
        if idx < 0:
            return value
        item = value[idx]
        if isinstance(item, str):
            new_item = item[: max(0, len(item) - cut)]
        else:
            new_item = str(item)[: max(0, len(str(item)) - cut)]
        return value[:idx] + [new_item] + value[idx + 1 :]
    if isinstance(value, dict):
        best_key = None
        best = -1
        for k, v in value.items():
            ln = len(v) if isinstance(v, str) else len(str(v))
            if ln > best:
                best = ln
                best_key = k
        if best_key is None:
            return value
        out = dict(value)
        v = out[best_key]
        if isinstance(v, str):
            out[best_key] = v[: max(0, len(v) - cut)]
        else:
            out[best_key] = str(v)[: max(0, len(str(v)) - cut)]
        return out
    text = str(value)
    return text[: max(0, len(text) - cut)]


def _iter_source_dicts(data: Any) -> list[dict]:
    if data is None:
        return []
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    return []


def compile(
    node: str,
    *,
    twin: dict,
    job: dict,
    state: Optional[dict] = None,
    policies: Optional[dict] = None,
    events: Optional[Any] = None,
) -> dict:
    """Build least-privilege context for a node.

    Returns {context, provenance, chars, truncated, tokens_est}.
    """
    if node not in NODE_FIELDS:
        raise ValueError(f"unknown node {node}")
    budget = NODE_BUDGETS[node]
    wanted = NODE_FIELDS[node]

    sources: list[tuple[str, Any, str]] = [
        ("twin", twin or {}, "twin"),
        ("job", job or {}, "verified"),
        ("state", state or {}, "inferred"),
        ("policies", policies or {}, "inferred"),
        ("events", events or {}, "inferred"),
    ]
    lookup: dict[str, tuple[Any, str, str]] = {}
    for src_name, data, trust in sources:
        for block in _iter_source_dicts(data):
            for k, v in block.items():
                low = str(k).lower()
                if low not in lookup:
                    lookup[low] = (v, src_name, trust)

    context: dict[str, Any] = {}
    provenance: list[dict] = []
    for canonical in wanted:
        if _is_denied_key(canonical):
            continue
        aliases = FIELD_ALIASES.get(canonical, [canonical])
        found = None
        for alias in aliases:
            hit = lookup.get(alias.lower())
            if hit is not None:
                found = (alias, hit)
                break
        if found is None:
            continue
        _alias, (val, src_name, trust) = found
        if _is_denied_key(_alias):
            continue
        clean = _sanitize_value(val)
        context[canonical] = clean
        provenance.append({"field": canonical, "source": src_name, "trust": trust})

    def total_chars(ctx: dict[str, Any]) -> int:
        return sum(_field_len(v) for v in ctx.values())

    chars = total_chars(context)
    truncated: list[str] = []
    guard = 0
    while chars > budget and context and guard < 50:
        guard += 1
        longest = max(context.keys(), key=lambda k: _field_len(context[k]))
        if _field_len(context[longest]) <= 0:
            break
        excess = chars - budget
        context[longest] = _truncate_value(context[longest], excess)
        if longest not in truncated:
            truncated.append(longest)
        chars = total_chars(context)

    return {
        "context": context,
        "provenance": provenance,
        "chars": chars,
        "truncated": truncated,
        "tokens_est": chars // 4,
    }


def resume_to_claims(source_text: str) -> list[dict]:
    """Split resume bullets into claims with heuristic types + evidence refs."""
    if not source_text:
        return []
    out: list[dict] = []
    lines = (source_text or "").splitlines()
    for idx, raw in enumerate(lines, start=1):
        if not _BULLET_RE.match(raw):
            continue
        claim = _BULLET_RE.sub("", raw).strip()
        if not claim:
            continue
        words = set(_WORD_RE.findall(claim.lower()))
        ctype = "skill" if (words & TECH_TOKENS) else "experience"
        out.append(
            {
                "claim": claim,
                "claim_type": ctype,
                "evidence_ref": f"resume:line {idx}",
                "confidence": 0.6,
            }
        )
    return out
