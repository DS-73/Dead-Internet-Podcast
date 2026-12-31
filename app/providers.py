import json
import os

import httpx
from fastapi import HTTPException

from .cooldowns import cooldown, retry_delay

SAFEGUARD = "openai/gpt-oss-safeguard-20b"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"


def settings(provider, safety):
    if provider == "gemini":
        model = os.getenv("GEMINI_MODEL") or "gemini-3.1-flash-lite"
        return GEMINI_URL, {"model": model, "max_tokens": 1024, "reasoning_effort": "minimal"}
    model = SAFEGUARD if safety else os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"
    url = os.getenv("GROQ_BASE_URL") or "https://api.groq.com/openai/v1"
    params = {"model": model, "max_completion_tokens": 1024}
    if model.startswith("openai/gpt-oss"):
        params["reasoning_effort"] = "low"
    return url.rstrip("/"), params


async def complete(client, prompt, data, field, schema):
    safety = field == "allowed"
    order = ("groq", "gemini") if safety else ("gemini", "groq")
    attempted = []
    for provider in order:
        key = os.getenv(provider.upper() + "_API_KEY")
        if not key:
            continue
        attempted.append(provider)
        if await cooldown(client, provider):
            continue
        url, params = settings(provider, safety)
        payload = {
            **params,
            "messages": [{"role": "system", "content": prompt},
                         {"role": "user", "content": data}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": field,
                "schema": {"type": "object", "properties": {field: schema},
                           "required": [field], "additionalProperties": False},
            }},
        }
        try:
            response = await client.post(
                url + "/chat/completions", json=payload,
                headers={"Authorization": f"Bearer {key}"},
            )
        except httpx.RequestError:
            await cooldown(client, provider, 0)
            continue
        if response.status_code >= 400:
            delay = retry_delay(response)
            if response.status_code in (401, 403):
                delay = max(delay, 300)
            await cooldown(client, provider, delay)
            continue
        try:
            choice = response.json()["choices"][0]
            if choice["finish_reason"] == "content_filter":
                raise HTTPException(400, "Let's try another topic.")
            if choice["finish_reason"] != "stop":
                raise ValueError
            result = json.loads(choice["message"]["content"])
            if not isinstance(result, dict) or set(result) != {field}:
                raise ValueError
            if safety and type(result[field]) is not bool:
                raise ValueError
            return result[field], provider
        except (ValueError, TypeError, KeyError, IndexError):
            await cooldown(client, provider, 0)

    if not attempted:
        raise HTTPException(503, "Configure a Gemini or Groq API key on the server.")
    wait = max(1, min([await cooldown(client, name) for name in attempted]))
    message = "Safety check unavailable." if safety else "Podcast generation unavailable."
    raise HTTPException(429, f"{message} Retry in {wait} seconds.",
                        headers={"Retry-After": str(wait)})
