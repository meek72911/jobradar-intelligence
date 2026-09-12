import redis

from .config import settings

_r = None


def redis_client():
    global _r
    if _r is None:
        _r = redis.from_url(settings.upstash_redis_url, decode_responses=True)
    return _r
