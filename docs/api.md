# HTTP API

[Documentation](README.md) · [Sequence diagram](architecture.md#how-the-studio-overlaps-work) · [Route source](../app/main.py)

Use `http://127.0.0.1:8000` locally. Send JSON with `Content-Type: application/json`. Clients never need a provider key. Keep the same network identity during an episode.

| Route | Purpose |
| --- | --- |
| `GET /` · `GET /studio` | Landing page and mixing desk |
| `GET /static/{path}` | Browser scripts, styles, and artwork |
| `GET /docs` · `GET /openapi.json` | Interactive API explorer and generated schemas |
| `POST /api/turn` | One combined turn by default. Send `X-Turn-Mode: draft` for writing only. |
| `POST /api/speech` | Finalize one signed draft, including a possible text-only result |

## Combined client

With the local server running and configured, this example makes two live requests. It prints only the spoken lines, strips playback data from history, and waits between turns. Run it from the repository root on macOS or Linux.

```sh
.venv/bin/python - <<'PY'
import time
import httpx

body = {"topic": "Why do cats purr?", "history": []}
with httpx.Client(base_url="http://127.0.0.1:8000", timeout=120) as client:
    for index in range(2):
        if index:
            time.sleep(7)
        response = client.post("/api/turn", json=body)
        if not response.is_success:
            print(response.status_code, response.json()["detail"])
            break
        line = response.json()
        print(line["host"], line["text"])
        body["episode_id"] = line["episode_id"]
        body["history"].append({k: line[k] for k in ("host", "text", "signature")})
PY
```

For ten turns with bounded retries, use [tests/live.py](../tests/live.py) through `./test.sh "Why do cats purr?"`.

## Request fields

```json
{
  "topic": "Why do cats purr?",
  "preset_a": "Witty historian",
  "preset_b": "Curious skeptic",
  "history": []
}
```

| Field | Rules |
| --- | --- |
| `topic` | Required string, 1–300 characters after trimming, no control characters. Keep it unchanged. |
| `preset_a`, `preset_b` | Omission selects the defaults above. Explicit JSON `null` selects the original base role. See [names](providers.md#personality-selection). |
| `history` | Defaults to an empty list. At most nine prior signed lines, alternating A then B. Preserve exact text and signatures. |
| `episode_id` | Omit on a new writing request. Required for continuations and all speech requests, even speech for turn one. |
| `turn` | Speech requests only. The draft’s `host`, `text`, and `signature`, separate from prior history. |

Use only the documented fields. The server strips known playback fields from history for compatibility. It rejects mixed episode IDs. A signature is 64 lowercase hex characters. Treat it and the episode ID as opaque strings.

## Draft and speech client

1. Send the JSON above to `/api/turn` with `X-Turn-Mode: draft`. A 200 returns `episode_id`, `host`, `text`, and `signature`.
2. Copy the episode ID to the top level of the original body. Put the other three response fields in `turn`. POST to `/api/speech` with the original prior history.
3. Replace the draft signature with the returned final signature before adding the line to finalized history. This also applies to text-only responses.
4. For the next draft, omit `turn`. Only the last history entry may still be a draft. Wait for the earlier speech result before requesting the next speech. Stop after ten lines.

A combined response and a speech response share this shape. The strings in angle brackets stand for server-generated values. This example shows a successful text-only turn.

```json
{
  "episode_id": "<episode ID>",
  "host": "A",
  "text": "Cats can purr when they're nervous. What else could that sound mean?",
  "signature": "<final signature>",
  "audio_mime": null,
  "audio_base64": null,
  "word_timings": []
}
```

When available, `audio_base64` carries the complete clip without a data URL prefix. The MIME type is `audio/wav` or `audio/mpeg`. Each timing has a string `word` and nonnegative integers `start_ms` and `end_ms` relative to clip start. Provider selection appears in server logs.

## Errors and recovery

The app returns a JSON `detail` string for handled errors. Use status and headers to decide what to do.

| HTTP | Meaning | Client action |
| --- | --- | --- |
| 400 | Safety rejection, changed episode context, or invalid signature | Follow the message. Start fresh with an appropriate topic. |
| 409 | Used or expired position, replay, or conflicting request | Stop the queue. Restart if the successful response was lost. |
| 422 | Invalid fields, roles, topic, or history shape | Correct the request. |
| 429 + `X-Episode-Limit: daily` | Visitor or site window full | Do not auto-retry. Wait for window expiry. |
| 429 + `Retry-After` | Pacing or provider cooldown | Wait the indicated seconds and retry the same writing request within a bounded budget. |
| 500 | Unexpected application failure | Inspect server logs before resubmitting. |
| 502 | Generated speech text still invalid after a rewrite | The studio retries the writing request once. |
| 503 | Missing configuration, unverified visitor, or unavailable shared state | Check [operations](operations.md). |

Requests consume positions. There is no response cache or idempotency key. Avoid blindly replaying a disconnected speech call or starting another episode after an uncertain first response.
