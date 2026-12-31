# Configuration and operations

[Documentation](README.md) · [Run locally](../README.md#run-locally) · [State and privacy](security.md)

## Configuration reference

[main.py](../app/main.py) loads the root `.env` through python-dotenv at startup. Existing environment variables take precedence. Restart the server after local edits. Redeploy after changing hosted settings. Keep the tracked [template](../.env.example) free of real keys.

| Setting | Default or requirement | Operational effect |
| --- | --- | --- |
| `HISTORY_SIGNING_KEY` | Required for episodes | Use a stable random secret shared across workers. Generate with `.venv/bin/python -c 'import secrets; print(secrets.token_hex(32))'`. |
| `GEMINI_API_KEY` | Server credential | Gemini chat, backup safety, and speech |
| `GROQ_API_KEY` | Server credential | Groq safety and backup writing |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Gemini chat and classification |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq writing. The safety model is fixed separately. |
| `GROQ_BASE_URL` | `https://api.groq.com/openai/v1` | Trusted chat endpoint receiving the Groq bearer token |
| `VISITOR_EPISODES_PER_DAY` | `3` | Starts per hashed IP in a fixed 24-hour window |
| `SITE_EPISODES_PER_DAY` | `8` | Starts across the site in a separate 24-hour window |
| `UPSTASH_REDIS_REST_URL` | HTTPS endpoint | Required in shared mode |
| `UPSTASH_REDIS_REST_TOKEN` | Write-capable REST token | Required in shared mode, including permission for Lua scripts |
| `VERCEL` | Platform-provided | A nonempty value enables trusted Vercel IP handling and mandatory Redis. Leave unset locally. |
| `TTS_PROVIDER` | `gemini` | Use `edge` to skip Gemini or `text` to disable audio |
| `GEMINI_TTS_RPM` / `GEMINI_TTS_RPD` | `3` / `10` | Attempt caps per clock minute and Pacific day |
| `GEMINI_TTS_VOICE_A` / `GEMINI_TTS_VOICE_B` | `Zephyr` / `Puck` | Gemini voice identifiers |
| `GEMINI_TTS_STYLE_A` / `GEMINI_TTS_STYLE_B` | Lively podcaster / relaxed skeptic | Base delivery when no personality supplies a direction |
| `HOST_A_VOICE` / `HOST_B_VOICE` | `en-US-AvaMultilingualNeural` / `en-US-AndrewMultilingualNeural` | Edge voice identifiers |

Use both API keys for full fallback. One configured chat provider can handle both moderation and writing. With neither, the UI still loads but generation cannot start. The app cannot verify project billing status. For a free-tier deployment, use unbilled projects and check provider dashboards before live testing. App caps count attempts and cannot guarantee provider availability.

Set limits to nonnegative integers. Zero on either episode limit blocks new starts. Zero on either speech cap routes Gemini speech attempts to Edge. The default speech budget can cover at most ten Gemini lines per Pacific day across all visitors, so hearing Edge during normal use is expected.

## Vercel deployment

1. Import the repository root as a FastAPI project. The app object is `app.main:app`. Dependencies come from [requirements.txt](../requirements.txt) and the frontend is served from `app/static/`. There is no frontend build command.
2. Provision an Upstash Redis database. Use separate preview and production databases because all deployments use the same key prefix. Use separate signing secrets for isolated environments.
3. Configure both provider keys, the signing key, and both Upstash REST settings in the target Vercel environment. Ensure Vercel system variables are enabled. Keep the trusted IP header behind the platform proxy.
4. Deploy and open `/` and `/studio` directly. Check the static assets for HTTP 200. These requests do not exercise Redis or provider authentication.
5. In preview, run the [browser checklist](development.md#browser-checklist) with a harmless topic. Confirm both API calls succeed, the hosts alternate, and the episode counter advances. Check logs for provider selection.
6. If a release breaks playback, compare asset versions and environment settings first. Restore the previous known-good deployment if needed. Keep its compatible signing key and database. Clients with incompatible signed history may need a fresh start.

## Vercel Web Analytics

Enable **Web Analytics** for the project in the [Vercel dashboard](https://vercel.com/dashboard), then deploy again so Vercel serves its analytics routes. See the [official setup guide](https://vercel.com/docs/analytics/quickstart).

The [deferred loader](../app/static/analytics.js) runs on production and preview hosts ending in `.vercel.app`. Local development skips the tracking script. If you configure a custom domain, add its exact hostname to the loader condition. Both the landing page and studio load as separate documents, so each navigation can record a page view. The app sends no custom events or podcast content. Keep sensitive information out of URLs.

To verify, visit `/` and follow **Enter studio** on the deployment. In the browser Network panel, check that `/_vercel/insights/script.js` loads successfully and a page-view request follows each page load. Confirm visits in the project’s Analytics dashboard. If the script returns 404, verify that Analytics was enabled before the latest deployment. A content blocker may also prevent collection. Playback works independently of analytics.

## Troubleshooting by symptom

| Observation | First check | Recovery |
| --- | --- | --- |
| Studio loads but every start returns 503 | Signing key, provider keys, Vercel IP header, Upstash URL and token | Correct the missing setting or restore Redis. A partial Redis configuration also activates shared mode locally. |
| 429 with `X-Episode-Limit` | Visitor and site windows | Wait for expiry. Use a separate preview database for limit tests. |
| 429 with `Retry-After` | Pacing or provider cooldown | Respect the delay. Check account quotas if it recurs. |
| 400 after a network or preset change | Episode binding or moderation message | Start a new episode with unchanged settings and a safe topic. |
| 409 after a disconnected request | Position already consumed or expired | Restart the episode. There is no stored clip to recover. |
| All lines use Edge | Speech cap, provider setting, or signed fallback | Check the first speech failure. Recovery applies to new episodes once cooldown clears. |
| No audio from Andrew | Voice name, elapsed time, attempt number, and connection error type | Run `./test.sh --audio --edge-only --host B --check` from a configured local environment. |
| Gemini speech fails only on machines without timezone data | Python availability of `America/Los_Angeles` | Install IANA timezone data for that Python environment, such as the `tzdata` package. |

### Read the logs

```text
Podcast turn=4 provider=gemini
TTS host=B provider=edge tts_fallback_active=true
```

This is a normal combination. Gemini wrote turn four while Edge handled its speech. The second line announces routing. Look for an Edge success with `audio_bytes` or a final `provider=text` message to confirm the outcome. A speech failure log includes the exception type and elapsed milliseconds. Avoid logging authorization headers, request bodies, or raw provider errors.
