# Security, privacy, and state

[Documentation](README.md) · [Admission code](../app/episodes.py) · [History validation](../app/podcast.py)

## Trust boundaries

The browser controls the submitted topic, presets, and history. Pydantic checks types, sizes, and speaker order. The server authenticates the episode and transcript before reserving work. Moderation evaluates the topic and prior dialogue on every writing request. Generated text passes format checks. Moderation is a model judgment and can make mistakes.

1. On Vercel, require one valid IP in `x-vercel-forwarded-for`. Normalize IPv4-mapped IPv6 addresses. Locally use the connection address. The visitor key is a keyed hash of the address. A shared IP shares quota and a network change can invalidate a session.
2. Create a random 16-byte nonce and authenticate it with the visitor, topic, and ordered personality pair. This produces the episode ID.
3. Each HMAC-SHA256 signature binds the episode ID, topic, pair, and all host/text pairs through that position. Audio and timings do not enter this payload. Comparisons use `hmac.compare_digest`.
4. Drafts have a separate signing context. Only the most recent entry can be a draft during lookahead. Finalizing a line requires a matching draft and finalized prior signatures. The signed Edge fallback state can transition only once.
5. The episode store enforces position and expiration. A valid signature alone cannot authorize repeating a consumed position.

Signatures provide integrity. Anyone with a response can read the text. Use HTTPS, keep credentials on the server, and avoid sharing raw request captures. Rotating `HISTORY_SIGNING_KEY` invalidates active signatures and changes visitor hashes.

## Redis key reference

[Shared mode](../app/cooldowns.py) activates when `VERCEL` or either Upstash setting is nonempty. The app requires both HTTPS REST credentials in this mode. It uses atomic Lua scripts over REST. For a single local process without those settings, locks protect in-memory maps.

All keys below share the `podcast:` prefix. Use separate databases for isolated deployments.

| Key suffix | Value or purpose | Expiry |
| --- | --- | --- |
| `visitor:<hash>`, `site` | Hashes of admitted episode nonces | Independent 24-hour windows starting at first admission |
| `episode:<nonce>` | Claimed writing position, 1–10 | 24 hours from start |
| `episode:<nonce>:pace` | Blocks early continuation | 7 seconds per accepted writing claim |
| `episode:<nonce>:speech:<position>` | One-use speech marker set with NX | Remaining episode lifetime |
| `gemini`, `groq` | Chat provider cooldown | Current backoff |
| `<provider>:failures` | Chat failure count | Backoff plus 600 seconds |
| `gemini-tts` | Speech cooldown | Longest applicable delay |
| `gemini-tts:min:<minute>` | Attempts in a clock minute | 120 seconds after increment |
| `gemini-tts:day:<date>` | Attempts by Pacific calendar date | 172,800 seconds after increment |

Bucket names change at the minute or date boundary. The longer expiration times allow old counters to disappear automatically. Episode windows do not reset at midnight.

## Failure and data handling

Both admission windows are checked together. A failed moderation or writing call triggers an undo attempt for the still-current claim. A successful start counts even if stopped. Crashes, lost responses, or storage outages can leave reservations until expiry. Redis failure during admission or continuation blocks the request. Failure of the speech quota check alone can send an already admitted line to Edge.

Redis receives opaque identifiers, counts, and expiration data. The browser holds the transcript and playback data. Chat providers can receive the full topic and prior dialogue. Speech providers receive the current line. Gemini speech also receives delivery instructions. The app writes no media files. Infrastructure access logs and external provider retention are separate from application storage.

Keep `.env.example` free of credentials. If a secret is published, revoke and replace it with its issuer, update deployment settings, redeploy, and check for unexpected usage. Do not paste secrets, full episode IDs, signatures, or Base64 audio into bug reports.
