"""Read-only beta preflight: python -m app.workers.staging_check."""

import json

from ..core.config import settings
from ..core.supabase import supabase

REQUIRED_COLUMNS = {
    "companies": "source,ats_type,careers_url",
    "profiles": "work_authorization,remote_mode,sponsorship_required",
    "applications": "outcome",
}


def check() -> dict:
    if not (settings.supabase_url.strip() and settings.supabase_service_key.strip()):
        return {"status": "configuration_error"}

    try:
        db = supabase()
    except Exception:
        return {"status": "connection_failed"}

    for table, columns in REQUIRED_COLUMNS.items():
        try:
            # Validate the projection without returning any account or job rows.
            db.table(table).select(columns, head=True).limit(1).execute()
        except Exception:
            return {"status": "schema_check_failed", "table": table}

    try:
        sources = (
            db.table("companies")
            .select("id", head=True, count="exact")
            .eq("ats_type", "unknown")
            .eq("source", "direct-careers")
            .not_.is_("careers_url", "null")
            .limit(1)
            .execute()
            .count
        )
    except Exception:
        return {"status": "source_check_failed"}
    if type(sources) is not int:
        return {"status": "source_check_failed"}
    if sources == 0:
        return {"status": "no_sources"}
    return {"status": "ok", "configured_direct_sources": sources}


def main() -> int:
    result = check()
    print(json.dumps(result), flush=True)
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
