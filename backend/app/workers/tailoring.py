"""Lane B: pre-tailor worker — build diffs at match time so review opens instantly."""

from __future__ import annotations

from ..core.logging import log
from ..core.supabase import supabase
from ..lib.fabcheck import check_tailored
from ..lib.openrouter import tailor


async def pretailor_pending(user_id: str, limit: int = 10) -> dict:
    sb = supabase()
    resumes = (
        sb.table("resumes")
        .select("*")
        .eq("user_id", user_id)
        .order("version", desc=True)
        .limit(1)
        .execute()
        .data
        or []
    )
    if not resumes:
        return {"tailored": 0, "blocked": 0, "error": "no resume"}
    source = resumes[0]["source_text"]
    matches = (
        sb.table("matches")
        .select("*, postings(jd_text)")
        .eq("user_id", user_id)
        .eq("status", "pending")
        .limit(limit)
        .execute()
        .data
        or []
    )
    tailored, blocked = 0, 0
    for m in matches:
        if m.get("tailored_diff_json"):
            continue
        jd = (m.get("postings") or {}).get("jd_text", "")
        try:
            out = await tailor(source, jd)
        except Exception as e:
            log.warning(f"pretailor skip {m['id']}: {e}")
            continue
        check = check_tailored(out, source)
        if not check["ok"]:
            log.error(f"pretailor BLOCKED {m['id']}: {check['unsupported']}")
            blocked += 1
            continue
        sb.table("matches").update(
            {"tailored_diff_json": {"diff": out, "fabcheck": check}}
        ).eq("id", m["id"]).execute()
        tailored += 1
    return {"tailored": tailored, "blocked": blocked}
