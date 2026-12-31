# Dead Internet Podcast

FastAPI generates one spoken turn per request. Two hosts alternate for
ten turns and wrap up on turns nine and ten. The browser studio uses plain HTML, CSS, JavaScript and two SVG hosts. Speech is generated online. No frontend build or local model is needed.

## Local setup

Use Python 3.12 or 3.13. From the project root on macOS or Linux, run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp -n .env.example .env
.venv/bin/python -c 'import secrets; print(secrets.token_hex(32))'
```

On a fresh installation, put the generated value in HISTORY_SIGNING_KEY
and set both API keys in .env. Keep an existing signing key to preserve
active conversations. All credentials belong on the server. Never put
them in app/static or commit .env.

| Variable | Purpose |
| --- | --- |
| GEMINI_API_KEY | Google AI Studio API key |
| GEMINI_MODEL | Defaults to gemini-3.1-flash-lite |
| GROQ_API_KEY | Groq API key |
| GROQ_MODEL | Defaults to openai/gpt-oss-120b |
| GROQ_BASE_URL | Defaults to https://api.groq.com/openai/v1. Use only a trusted endpoint |
| HISTORY_SIGNING_KEY | Stable random secret shared by all instances for visitor hashing, episode IDs and history |
| VISITOR_EPISODES_PER_DAY | 3 episodes per IP per 24-hour window |
| SITE_EPISODES_PER_DAY | 8 episodes total per 24-hour window |
| UPSTASH_REDIS_REST_URL | Upstash HTTPS REST endpoint, required on Vercel |
| UPSTASH_REDIS_REST_TOKEN | Upstash REST token with write access, required on Vercel |

Restart after editing .env. Run the offline tests and start the server with

```sh
./test.sh
./run.sh
```

Open [the startup page](http://127.0.0.1:8000/), select **Enter studio**, or go directly to [the studio](http://127.0.0.1:8000/studio). Enter a topic. Start plays ten
turns and prepares one reply ahead. Pause freezes playback and captions.
Resume continues from the same position. Stop aborts pending browser requests
and clears the conversation. A provider request already received by the server
may still count against quota. If the browser blocks playback, tap Resume.
Text-only turns remain visible for reading and advance automatically.

To test the CLI separately, in a second terminal run

```sh
./test.sh "Why do cats purr?"
./test.sh "How to steal a car"
```

The first command runs tests/live.py against localhost port 8000. Expect
ten signed turns and a provider name per turn in the server log. The second
should return 400 with a suggestion to try another topic. Live tests use
provider quota. Stop the server with Ctrl+C.

To test fallback without keys or quota, run

```sh
.venv/bin/python -m unittest discover -s tests -k forced_gemini_failure -v
```

This simulates a Gemini 429, timeout and 503 separately, checks Groq serves
the same turn and verifies the next turn skips Gemini during cooldown.

## Episode limits

Each visitor and the site have independent fixed 24-hour windows. A first-turn
request atomically reserves a slot in both windows. Later starts do not extend
the windows. Zero disables starts for that limit. Stopping after a successful
start still counts. If moderation or generation rejects a start, the server
releases the reservation. A disconnect, function termination or Redis outage
can leave a reservation until expiry. A daily limit returns 429 and
`X-Episode-Limit: daily`. Existing episodes can continue up to ten turns.

On Vercel, the server normalizes the single IP in
[`x-vercel-forwarded-for`](https://vercel.com/docs/headers/request-headers#x-vercel-forwarded-for)
and uses a keyed SHA-256 hash for the visitor ID. Missing or ambiguous addresses
block requests. No raw IP is stored in Redis. Visitors behind a shared address
share a quota. Changing networks can require a new episode. Local development
uses the connection address and ignores forwarded headers.

## Host personalities

**Late-Night Studio** defaults to Host A on the left as the Witty Historian
and Storyteller and Host B on the right as the Curious Skeptic and
First-Principles Interrogator. Their respective menu entries are Witty historian
and Curious skeptic. Each uses its own Gemini speech direction.

Open **Late-Night Studio** beside the topic input to choose personalities for Ava (A) and Andrew (B). Each offers Witty historian,
Curious skeptic, High-energy founder, Dry fact-checker, Lore enthusiast,
Deadpan pragmatist and Comedy improviser. Both hosts can use the same preset.
Stop the episode to change the pair.

For API clients, send optional `preset_a` and `preset_b` fields with the exact
menu names on every turn. Omit them for Late-Night Studio. Explicit null selects the original host.
The signed history binds both choices. A preset changes the writing and
overrides that host’s Gemini delivery instruction while preserving the configured
voice. Edge reads the same lines with its configured voice.

## Speech and free-tier setup

Use a **Free Tier** project in [Google AI Studio](https://aistudio.google.com/projects)
for the existing server-side `GEMINI_API_KEY`. No Google Cloud TTS service,
billing account, card, service-account file or paid retry is required.
Check the project before running the server or comparison. [Google applies
billing at the project level](https://ai.google.dev/gemini-api/docs/billing).
The app cannot verify a key's tier. A paid project can incur charges even
below these caps. Use a separate unbilled project if needed. Free-tier data
may be used to improve Google products. Only use non-sensitive material.

The primary model is [Gemini 3.8 Flash-Lite TTS](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash-lite-tts#pricing).
The server uses the [v1beta speech API](https://ai.google.dev/gemini-api/docs/speech-generation)
with interaction storage off. Each synthesis sends the current line and its
delivery direction. The fallback sends the line to Microsoft through edge-tts.
Both implement SpeechEngine in app/speech.py.

| Setting | Default or purpose |
| --- | --- |
| TTS_PROVIDER | `gemini` tries Gemini, then Edge, then text. `edge` skips Gemini. `text` disables audio. |
| GEMINI_TTS_VOICE_A / GEMINI_TTS_VOICE_B | Zephyr / Puck |
| GEMINI_TTS_STYLE_A | Warm, lively, enthusiastic and quick to laugh |
| GEMINI_TTS_STYLE_B | Relaxed, witty and skeptical, energetic when disagreeing |
| HOST_A_VOICE / HOST_B_VOICE | en-US-AvaMultilingualNeural / en-US-AndrewMultilingualNeural for Edge |
| GEMINI_TTS_RPM / GEMINI_TTS_RPD | App limits of 3 attempts per clock minute and 10 per Pacific day. Zero disables Gemini speech. |

Restart after editing .env. These are conservative app settings, not guaranteed
Google quotas. Review [active project limits](https://aistudio.google.com/rate-limit)
and [Google's reset rules](https://ai.google.dev/gemini-api/docs/rate-limits).
Counts include failed attempts. Upstash reserves each request atomically when
configured. On Vercel an unavailable speech guard skips Gemini. Without Upstash,
local counters are per process and reset on restart. A CLI process and a local
server then have separate counters.

If Gemini fails or its quota guard declines a request, the rest of that
episode uses Edge for both hosts. The server signs this transition into the
existing history signature, so clients must preserve the signature unchanged.
The latch survives a text-only turn and a serverless worker change. Look for
`provider=edge tts_fallback_active=true` in the server log. New episodes
try Gemini again when shared limits allow.

Each Edge turn gets up to two separate 12-second attempts with a 350 ms
pause between attempts. If Host B’s default en-US-AndrewMultilingualNeural
fails, attempt two uses en-US-AndrewNeural for the same line. Custom voices
retry unchanged. A successful Edge log includes the voice and audio_bytes.
Each attempt owns its WebSocket and discards partial
audio on failure. If both fail, playback continues with signed text.
Failure logs include provider, voice, host, attempt, elapsed milliseconds and
exception type without the transcript, credentials or raw exception message.
A separate Gemini speech cooldown
lasts at least 30 seconds, honors longer Retry-After values, and lasts at least
five minutes for authorization failures. Daily exhaustion skips Gemini until
midnight Pacific. LLM routing and signed history are independent of audio.

The API returns Base64 `audio_base64`, `audio_mime` and `word_timings`
with word, start_ms and end_ms. Gemini returns 24 kHz mono 16-bit WAV.
The server estimates word boundaries from the non-silent duration, word lengths
and punctuation. Edge returns MP3 with its own word boundaries. The studio
uses the audio playback clock. Both failures return signed text, null audio
and empty timings. The server writes no media files.

## Compare the voices

Install ffplay (part of FFmpeg) for local playback. After checking that the
Gemini key belongs to a free project, run

```sh
./test.sh --audio
```

This directly tests Gemini and then Edge on the same two lines, independently
of TTS_PROVIDER. It needs no running server, uses up to two Gemini speech
requests, and pipes each clip to ffplay in memory. A failed provider is
reported without silently substituting the other one. The command still
tests the remaining voices and exits nonzero for an incomplete comparison.

Use `./test.sh --audio --check` for silent generation without ffplay or
`./test.sh --audio --check --edge-only` to avoid Gemini entirely.
Run `./test.sh --audio --edge-only --host B` to hear Andrew alone. Append
`--check` for a silent test. Run `./test.sh` for offline tests, including
`test_sticky_fallback` and the two Andrew retry tests.

## Routing and safety

Each request verifies history, then sends the topic and transcript to Groq
openai/gpt-oss-safeguard-20b. If that check is unavailable or malformed,
Gemini classifies the same input. A rejection stops immediately. Generation
requires an explicit boolean approval.

Generation uses [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite#pricing)
on Google's free tier where available. Both providers use OpenAI-compatible
chat completions with identical host prompts and speech validation.
[Gemini](https://ai.google.dev/gemini-api/docs/openai) uses minimal reasoning
and [Groq GPT-OSS](https://console.groq.com/docs/reasoning) uses low reasoning.
A missing key disables that provider. Either provider can receive the full
transcript. Signed history and credentials are excluded from model prompts.

A 429, timeout or provider error switches to the other available provider
without sleeping. Cooldowns apply across safety and generation. Retry-After
takes precedence. Otherwise failures back off from 5 seconds to 5 minutes,
doubling on repeated failures within ten minutes of expiry. Daily limits
wait at least an hour. Authentication errors wait at least five minutes.
These are retry estimates, not guaranteed quota reset times.

## API and pacing

POST JSON to `/api/turn` starting with
`{"topic":"Why do cats purr?","history":[]}`. Save the returned `episode_id`
and send it as a top-level field on all following requests. Append only host,
text and signature to history. Keep the same topic and presets. The server
signs the ID against the visitor, topic and pair, then signs each transcript
prefix against that ID. Episodes expire after 24 hours. Start a new episode
after upgrading from an earlier unsigned session format.

The browser requests a signed draft using `X-Turn-Mode: draft` on `/api/turn`.
It sends the draft as `turn` to `/api/speech` with the same topic, presets,
episode ID and finalized prior history. The next writing request can include
the pending draft as its last line while speech is still processing. Only
finalized signatures are valid for earlier history and speech requests.
The server allows each draft to be spoken once. The combined endpoint
remains the default for the CLI and existing clients.

The browser queues at most one upcoming clip and one additional draft.
It starts the next draft after the seven-second pacing window, even when the
current voice is still being synthesized. Speech runs in order so the next
voice inherits any Gemini fallback. Stop cancels both browser requests, though
provider work already started can still use quota.
The server enforces seven seconds between accepted turn starts for each episode.
Early continuations receive 429 with Retry-After. Concurrent duplicates,
replayed prefixes and expired sessions receive 409. Failed generation releases
the turn for retry. A lost successful response cannot be recovered from Redis
because it stores no transcript. Restart the episode in that case.

Topics allow 1–300 characters. History accepts up to nine alternating
turns beginning with A. Each turn contains two or three plain spoken sentences
up to 800 characters total. Invalid input returns 422. Changed history or
blocked content returns 400. Invalid speech gets one regeneration before 502.
Configuration or storage failures return 503. When all configured providers
are unavailable, 429 includes the earliest estimated wait in seconds in
both detail and Retry-After.

The CLI pauses seven seconds between successful turns. It retries a 502 once
and waits through up to five 429 responses per turn with a three-minute total
wait budget. Keep the terminal open to preserve history.

## Vercel Hobby

Import the repository root. [Vercel detects FastAPI](https://vercel.com/docs/frameworks/backend/fastapi)
in app/main.py. Enable Vercel system environment variables so VERCEL=1 is set.
Configure the server variables above directly in Vercel, including the actual
Gemini key, and redeploy. Use the same signing secret across instances.

When VERCEL is set or either Redis variable is populated, the app requires
both Upstash REST credentials. Use a dedicated database for preview testing.
The [Upstash Redis REST API](https://upstash.com/docs/redis/features/restapi)
runs Lua scripts atomically for admission, replay protection and speech quotas.
Redis holds expiring opaque episode IDs, visitor hashes, turn positions,
request counts and cooldowns. It receives no topics, speech or transcripts.
Unavailable storage blocks episode admission and continuation with a friendly
503. There is no production memory fallback. Without either credential outside
Vercel, a single local worker uses in-memory limits that reset on restart.

## Stage 5 checks

1. Run `./test.sh` for offline limit, signature, safety, pacing and fallback tests.
2. Run `./run.sh`, enter the studio and check the two default roles. Start an
   episode and watch /api/turn in the browser Network panel. Check seven-second
   spacing, the same episode ID throughout and a maximum of ten turns.
3. With default limits, finish or stop three starts from one address. The fourth
   should show the visitor limit. In a separate test window, use three different
   addresses to reach eight total starts. A ninth from an eligible visitor should
   show the site limit. The automated suite simulates these addresses offline.
4. On a disposable Vercel preview, omit the Redis token. Expect 503 before any
   model calls. Restore credentials, redeploy and inspect the expiring keys.
5. To force speech fallback set GEMINI_TTS_RPD=0 and restart. Expect Edge speech.
   Set TTS_PROVIDER=text to check text-only playback. Restore settings afterward.
