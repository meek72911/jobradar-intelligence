from supabase import create_client

from .config import settings

_sb = None


def supabase():
    global _sb
    if _sb is None:
        _sb = create_client(settings.supabase_url, settings.supabase_service_key)
    return _sb
