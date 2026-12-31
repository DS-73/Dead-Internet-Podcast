"""Signed, visitor-bound episodes. Redis stores opaque IDs, counts and expiry only."""
import hmac
import ipaddress
import json
import math
import os
import secrets
import time
from threading import Lock

import httpx
from fastapi import HTTPException

from .cooldowns import redis_command, shared

DAY = 86400
PACE = 7
MAX_TURNS = 10
_windows = {}
_sessions = {}
_speech = {}
_lock = Lock()

# Hash cardinality counts starts. Removing a failed reservation by ID cannot
# accidentally decrement a subsequent 24-hour window. No sliding expiration.
_SCRIPT = """
local id, n, undo = ARGV[1], tonumber(ARGV[2]), tonumber(ARGV[3])
if undo == 1 then
  if tonumber(redis.call('GET', KEYS[3])) == n+1 then
    if n == 0 then
      redis.call('HDEL', KEYS[1], id)
      redis.call('HDEL', KEYS[2], id)
      redis.call('DEL', KEYS[3])
    else
      redis.call('DECR', KEYS[3])
    end
    redis.call('DEL', KEYS[4])
  end
  return 1
end
if n == 0 then
  for i=1,2 do
    if redis.call('HLEN', KEYS[i]) >= tonumber(ARGV[i+3]) then
      return -i
    end
  end
  for i=1,2 do
    redis.call('HSET', KEYS[i], id, 1)
    if redis.call('HLEN', KEYS[i]) == 1 then redis.call('EXPIRE', KEYS[i], 86400) end
  end
  redis.call('SET', KEYS[3], 1, 'EX', 86400)
else
  if n >= 10 or tonumber(redis.call('GET', KEYS[3])) ~= n then return -3 end
  local wait = redis.call('PTTL', KEYS[4])
  if wait > 0 then return 10 + math.ceil(wait/1000) end
  redis.call('INCR', KEYS[3])
end
redis.call('SET', KEYS[4], 1, 'EX', 7)
return 1
"""


def local_claim(keys, nonce, n, undo, limits):
    now = time.monotonic()
    with _lock:
        for store in (_windows, _sessions, _speech):
            for key in list(store):
                if store[key][0] <= now:
                    del store[key]
        session = _sessions.get(nonce)
        if undo:
            if session and session[1] == n + 1:
                if n:
                    _sessions[nonce] = (session[0], n, 0)
                else:
                    del _sessions[nonce]
                    for key in keys:
                        if key in _windows:
                            _windows[key][1].discard(nonce)
                            if not _windows[key][1]:
                                del _windows[key]
            return 1
        if not n:
            for i, key in enumerate(keys):
                if len(_windows.get(key, (0, ()))[1]) >= limits[i]:
                    return -(i + 1)
            for key in keys:
                _windows.setdefault(key, (now + DAY, set()))[1].add(nonce)
            expiry = now + DAY
        else:
            if not session or session[1] != n or n >= MAX_TURNS:
                return -3
            if session[2] > now:
                return 10 + math.ceil(session[2] - now)
            expiry = session[0]
        _sessions[nonce] = (expiry, n + 1, now + PACE)
        return 1


def visitor_id(request, secret):
    if os.getenv("VERCEL"):
        values = request.headers.getlist("x-vercel-forwarded-for")
        try:
            ip = ipaddress.ip_address(values[0].strip() if len(values) == 1 else "")
            address = str(getattr(ip, "ipv4_mapped", None) or ip)
        except ValueError:
            raise HTTPException(503, "We couldn't verify this visit. Please try again later.") from None
    else:
        address = request.client.host if request.client else "local"
    return hmac.digest(secret, ("visitor:" + address).encode(), "sha256").hex()


class Episode:
    def __init__(self, request, conversation, *, speech=False):
        secret = os.getenv("HISTORY_SIGNING_KEY", "").encode()
        if not secret:
            raise HTTPException(503, "The studio is temporarily unavailable.")
        visitor = visitor_id(request, secret)
        self.n = len(conversation.history)
        supplied = conversation.episode_id
        self.nonce = supplied[:32] if supplied else secrets.token_hex(16)
        message = json.dumps(["episode", self.nonce, visitor, conversation.topic, conversation.pair])
        self.token = self.nonce + "." + hmac.digest(secret, message.encode(), "sha256").hex()
        if bool(self.n or speech) != bool(supplied) or (supplied and not hmac.compare_digest(self.token, supplied)):
            raise HTTPException(400, "This episode has changed. Please start a new one.")
        self.keys = ["podcast:visitor:" + visitor, "podcast:site"]
        try:
            self.limits = [int(os.getenv("VISITOR_EPISODES_PER_DAY", "3")),
                           int(os.getenv("SITE_EPISODES_PER_DAY", "8"))]
        except ValueError:
            raise HTTPException(503, "The studio is temporarily unavailable.") from None

    async def claim_speech(self):
        """Consume a signed draft once, even if text generation has advanced."""
        position = self.n + 1
        if shared():
            key = "podcast:episode:" + self.nonce
            script = """
            local ttl = redis.call('PTTL', KEYS[1])
            if ttl <= 0 or tonumber(redis.call('GET', KEYS[1])) < tonumber(ARGV[1]) then return 0 end
            if redis.call('SET', KEYS[2], 1, 'PX', ttl, 'NX') then return 1 end
            return 0
            """
            async with httpx.AsyncClient() as client:
                accepted = await redis_command(client, [
                    "EVAL", script, 2, key, f"{key}:speech:{position}", position,
                ])
        else:
            with _lock:
                entry = _sessions.get(self.nonce)
                slot = (self.nonce, position)
                accepted = entry and entry[0] > time.monotonic() and entry[1] >= position and slot not in _speech
                if accepted:
                    _speech[slot] = (entry[0],)
        if accepted != 1:
            raise HTTPException(409, "This speech request has already been used or expired.")

    async def claim(self, undo=False):
        if shared():
            key = "podcast:episode:" + self.nonce
            async with httpx.AsyncClient() as client:
                result = await redis_command(client, [
                    "EVAL", _SCRIPT, 4, *self.keys, key, key + ":pace",
                    self.nonce, self.n, int(undo), *self.limits,
                ])
        else:
            result = local_claim(self.keys, self.nonce, self.n, undo, self.limits)
        if result == 1:
            return
        if result in (-1, -2):
            message = ("You've reached your daily episode limit. Please come back tomorrow."
                       if result == -1 else "Today's studio slots are full. Please try again tomorrow.")
            raise HTTPException(429, message, headers={"X-Episode-Limit": "daily"})
        if result == -3:
            raise HTTPException(409, "That turn was already requested or the episode expired. Please restart.")
        if 11 <= result <= 17:
            raise HTTPException(429, f"Please wait {result-10} seconds for the next turn.",
                                headers={"Retry-After": str(result-10)})
        raise HTTPException(503, "The studio is temporarily unavailable.")
