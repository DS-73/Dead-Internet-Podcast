"""Provider-wide backoff. Only counters and TTLs leave the process."""
import math
import os
import re
import time
from email.utils import parsedate_to_datetime
from threading import Lock

import httpx
from fastapi import HTTPException

_local = {}
_lock = Lock()

# Keep a failure count for ten minutes after expiry. Never shorten a concurrent limit.
_UPDATE = """
local n = redis.call('INCR', KEYS[2])
local delay = tonumber(ARGV[1])
if delay == 0 then delay = math.min(300, 5 * 2 ^ math.min(n - 1, 6)) end
delay = math.max(delay, redis.call('TTL', KEYS[1]))
redis.call('SET', KEYS[1], '1', 'EX', delay)
redis.call('EXPIRE', KEYS[2], delay + 600)
return delay
"""


def retry_delay(response):
    raw = response.headers.get("retry-after", "")
    try:
        delay = max(1, math.ceil(float(raw)))
    except (ValueError, OverflowError):
        try:
            delay = max(1, math.ceil(parsedate_to_datetime(raw).timestamp() - time.time()))
        except (TypeError, ValueError, OverflowError):
            delay = 0
    if response.status_code == 429 and re.search(
        r"daily|per[ _-]*day|\b[rt]pd\b|requests/day|tokens/day", response.text, re.I
    ):
        delay = max(delay, 3600)
    return delay


def shared():
    return bool(os.getenv("VERCEL") or os.getenv("UPSTASH_REDIS_REST_URL")
                or os.getenv("UPSTASH_REDIS_REST_TOKEN"))


async def cooldown(client, provider, delay=None):
    """Read seconds remaining, or record a failure (zero requests automatic backoff)."""
    if not shared():
        with _lock:
            now = time.monotonic()
            until, count = _local.get(provider, (0, 0))
            remaining = max(0, math.ceil(until - now))
            if delay is None:
                return remaining
            if now >= until + 600:
                count = 0
            wait = max(remaining, delay or min(300, 5 * 2 ** min(count, 6)))
            _local[provider] = (now + wait, count + 1)
            return wait

    key = f"podcast:{provider}"
    command = (["TTL", key] if delay is None else
               ["EVAL", _UPDATE, 2, key, key + ":failures", delay])
    result = await redis_command(client, command)
    return 1 if result == 0 else max(0, result)


async def redis_command(client, command):
    try:
        url = os.environ["UPSTASH_REDIS_REST_URL"]
        token = os.environ["UPSTASH_REDIS_REST_TOKEN"]
        if not url.startswith("https://") or not token:
            raise ValueError
        response = await client.post(url, json=command, timeout=3,
                                     headers={"Authorization": f"Bearer {token}"})
        response.raise_for_status()
        result = response.json()["result"]
        if type(result) is not int:
            raise ValueError
        return result
    except (KeyError, TypeError, ValueError, httpx.HTTPError):
        raise HTTPException(503, "The studio is temporarily unavailable. Please try again later.") from None
