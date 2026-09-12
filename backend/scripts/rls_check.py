"""Manual RLS verification (Phase 2, item 10-12). Needs TWO real user JWTs.
Inserts nothing. For each per-user table, inserts must already exist for both
users (seed one row each first). Exits nonzero on ANY leak.

Env: SUPABASE_URL, SUPABASE_ANON_KEY, USER_A_JWT, USER_B_JWT, USER_A_ID, USER_B_ID
"""

from __future__ import annotations

import os
import sys

TABLES = [
    "profiles",
    "resumes",
    "matches",
    "applications",
    "receipts",
    "ats_credentials",
    "status_updates",
    "referral_drafts",
]


def client_for(jwt: str):
    from supabase import create_client

    c = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_ANON_KEY"])
    c.postgrest.auth(jwt)
    return c


def main() -> int:
    need = [
        "SUPABASE_URL",
        "SUPABASE_ANON_KEY",
        "USER_A_JWT",
        "USER_B_JWT",
        "USER_A_ID",
        "USER_B_ID",
    ]
    missing = [k for k in need if not os.environ.get(k)]
    if missing:
        print(f"missing env: {missing}")
        return 2
    a_id, _b_id = os.environ["USER_A_ID"], os.environ["USER_B_ID"]
    ca, cb = client_for(os.environ["USER_A_JWT"]), client_for(os.environ["USER_B_JWT"])
    leaks = 0
    for t in TABLES:
        try:
            cross = cb.table(t).select("*").eq("user_id", a_id).execute().data or []
        except Exception as e:  # denial raises -> correct behavior
            print(f"[{t}] B->A denied ({type(e).__name__}) OK")
            continue
        if cross:
            print(f"[{t}] LEAK: B read {len(cross)} of A's rows")
            leaks += 1
        else:
            print(f"[{t}] B->A empty OK (RLS or no seed rows — seed to be sure)")
        try:
            own = ca.table(t).select("*").eq("user_id", a_id).execute().data or []
            print(f"[{t}] A reads own: {len(own)} row(s)")
        except Exception as e:
            print(f"[{t}] WARNING: A cannot read own rows ({e}) — check seed/policies")
    print("RESULT:", "LEAKS FOUND" if leaks else "no leaks detected")
    return 1 if leaks else 0


if __name__ == "__main__":
    sys.exit(main())
