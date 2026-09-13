from supabase import create_client

from .config import settings

_sb = None


def supabase():
    global _sb
    if _sb is None:
        _sb = create_client(settings.supabase_url, settings.supabase_service_key)
    return _sb


def single_or_none(query):
    """Run a .single() query, returning None instead of raising PGRST116 on
    zero rows. Every id-lookup route must use this — never bare .single()."""
    try:
        return query.single().execute().data
    except Exception:
        return None
