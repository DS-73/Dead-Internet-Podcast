"""Reserve Gemini speech calls before dispatch. No transcript or API key is stored."""
import os
import time
from datetime import datetime, timedelta
from threading import Lock
from zoneinfo import ZoneInfo

from .cooldowns import redis_command, shared

_KEY = "podcast:gemini-tts"
_lock = Lock()
_counts = {}
_until = 0

_RESERVE = """
if redis.call('EXISTS', KEYS[1]) == 1 then return 0 end
if tonumber(redis.call('GET', KEYS[2]) or 0) >= tonumber(ARGV[1]) or
   tonumber(redis.call('GET', KEYS[3]) or 0) >= tonumber(ARGV[2]) then return 0 end
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], 120)
redis.call('INCR', KEYS[3])
redis.call('EXPIRE', KEYS[3], 172800)
return 1
"""
_BLOCK = """
local ttl = math.max(redis.call('TTL', KEYS[1]), tonumber(ARGV[1]))
redis.call('SET', KEYS[1], '1', 'EX', ttl)
return ttl
"""


def pacific():
    return datetime.now(ZoneInfo("America/Los_Angeles"))


def until_reset():
    midnight = (pacific() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int(midnight.timestamp() - time.time()) + 1)


async def reserve(client):
    limits = int(os.getenv("GEMINI_TTS_RPM", "3")), int(os.getenv("GEMINI_TTS_RPD", "10"))
    if min(limits) <= 0:
        return False
    now = pacific()
    buckets = (f"{_KEY}:min:{int(now.timestamp()) // 60}", f"{_KEY}:day:{now.date()}")
    if shared():
        return await redis_command(client, ["EVAL", _RESERVE, 3, _KEY, *buckets, *limits]) == 1
    with _lock:
        if time.monotonic() < _until:
            return False
        if any(_counts.get(k, 0) >= cap for k, cap in zip(buckets, limits)):
            return False
        updated = {k: _counts.get(k, 0) + 1 for k in buckets}
        _counts.clear()
        _counts.update(updated)
        return True


async def block(client, seconds):
    global _until
    if shared():
        await redis_command(client, ["EVAL", _BLOCK, 1, _KEY, seconds])
    else:
        with _lock:
            _until = max(_until, time.monotonic() + seconds)
