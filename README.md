# Dead Internet Podcast

**[Open the live studio](https://dead-internet-podcast.vercel.app/studio)** · [Watch the demo](https://www.youtube.com/watch?v=Kydz5KX0Kpk) · [Technical documentation](docs/README.md) · [Run locally](#run-locally) · [Configuration](#configuration) · [Testing](#testing) · [Deploy to Vercel](#deploy-to-vercel)

Give Ava and Andrew a topic and listen as they turn it into a ten-turn podcast. Try **The weirdest accidental inventions** to hear Ava tell the story and Andrew question it. The hosts take five turns each and wrap up in the final two.

The studio runs in your browser. Python and FastAPI handle generation, moderation, and speech on the server. The frontend uses plain HTML, CSS, JavaScript, and SVG. You don't need Node.js, a build step, or a local AI model.

## Try an episode

Watch the [demo video](https://www.youtube.com/watch?v=Kydz5KX0Kpk) or try it yourself:

1. Open [dead-internet-podcast.vercel.app/studio](https://dead-internet-podcast.vercel.app/studio). The hosted demo needs no setup or personal API keys.
2. Type a family-friendly topic of up to 300 characters or pick a suggestion.
3. Keep **Late-Night Studio** for Ava the witty historian and Andrew the curious skeptic, or open the preset menu to change either personality.
4. Press **Start**. Follow the highlighted words in the center panel or expand **Transcript** to revisit completed turns.
5. Use **Pause** and **Resume** to control playback. **Stop** silences the audio, cancels pending browser requests, and lets you change the topic or hosts.

The mixing desk stays dark on desktop and mobile. Orange identifies Ava on the left and teal identifies Andrew on the right. The speaker halos, level bars, and waveform follow playback. Ten dots track episode progress. If speech is unavailable, the captions advance automatically.

The demo has a small shared allowance. The defaults are **3 episode starts per visitor** and **8 across the site** per 24-hour window. Stopping early still counts. Avoid sensitive topics because external providers process the conversation.

## Run locally

Use Python 3.12 or 3.13 and an internet connection for live episodes. The offline tests need no provider keys. FFmpeg is optional and only needed to listen to the CLI voice comparison.

### 1. Install dependencies

If you already have the repository, start in its root directory and skip the clone step.

```sh
git clone https://github.com/DS-73/Dead-Internet-Podcast.git
cd Dead-Internet-Podcast
```

On macOS or Linux, run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp -n .env.example .env
.venv/bin/python -c 'import secrets; print(secrets.token_hex(32))'
```

On Windows PowerShell, run

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

### 2. Configure the server

Open `.env` in the project root and fill in these three values for the full provider chain.

| Variable | Where to get it |
| --- | --- |
| `GEMINI_API_KEY` | Create a key in [Google AI Studio](https://aistudio.google.com/apikey) for writing, speech, and backup moderation. |
| `GROQ_API_KEY` | Create a key in the [Groq Console](https://console.groq.com/keys) for moderation and backup writing. |
| `HISTORY_SIGNING_KEY` | Paste the random string printed by the last command. Keep an existing secret stable across restarts. |

Leave both `UPSTASH_REDIS_REST_*` values empty for a single local server. Its counters and episode state reset when it restarts. Keep `VERCEL` unset locally.

> **Keep credentials private.** Put real values only in the ignored `.env` file or server environment variables. The repository tracks `.env.example`, so keep its credential fields blank. Never put keys in `app/static/`.

### 3. Start the studio

On macOS or Linux, run

```sh
./run.sh
```

On Windows PowerShell, run

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open [the local studio](http://127.0.0.1:8000/studio) directly or visit [the startup page](http://127.0.0.1:8000/) and select **Enter studio**. Try **Why do cats purr?** and check that both hosts take a turn. Keep the terminal open to see which providers served the episode. Press **Ctrl+C** to stop the server. Restart it after changing `.env`.

## Testing

Run these commands from the repository root on macOS or Linux. Start with the offline suite.

```sh
./test.sh
```

The equivalent PowerShell command is `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. The suite covers studio navigation, moderation, episode limits, signed history, pacing, provider failures, and speech retries.

To test the live API, leave the server running and open a second terminal.

```sh
./test.sh "Why do cats purr?"
./test.sh "How to steal a car"
```

The first command runs [the CLI client](tests/live.py) against port 8000. Expect ten alternating turns. The second checks moderation and should return HTTP 400 with a suggestion to try another topic. Live tests use provider quota and successful starts count toward episode limits.

To simulate Gemini failures without using quota, run

```sh
.venv/bin/python -m unittest discover -s tests -k forced_gemini_failure -v
```

This checks that Groq takes over after a Gemini 429, timeout, or 503 and that the next turn skips Gemini during cooldown. To compare the hosts’ voices, see [Compare the voices](#compare-the-voices).

## How an episode works

| Step | What happens |
| --- | --- |
| Admission | FastAPI checks the visitor and site limits, then binds the episode ID to the visitor, topic, and host choices. |
| Safety | Groq Safeguard checks the topic and history. Gemini takes over if the check fails. The episode needs explicit approval to proceed. |
| Writing | Gemini writes one reply at a time. Groq takes over on provider failure. The server signs each turn to detect edits and replay. |
| Speech | Gemini TTS reads the line. If it fails, the episode switches to Edge. If Edge also fails, the listener still gets the text. |
| Playback | The browser prepares the next reply while the current one is synthesized or played. The server enforces seven seconds between turn starts. |

The browser carries the signed transcript between requests. The server keeps only short-lived counters, cooldowns, and episode progress in memory locally or in Redis on Vercel. It writes no audio files.

## Configuration

The [environment template](.env.example) lists the settings. See [Speech and free-tier setup](#speech-and-free-tier-setup) for voice, delivery, and speech quota controls.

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

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The studio opens but generation fails | Check the server terminal, verify the API keys and signing secret in `.env`, then restart the server. |
| Playback waits between speakers | The seven-second pacing window can outlast a short line. Provider cooldowns can also delay a turn. Follow the wait message. |
| Captions appear without sound | Try **Resume** if autoplay was blocked. Check `TTS_PROVIDER` and the server speech logs. Use `./test.sh --audio --check` to test synthesis without speakers. |
| A daily limit appears | Wait for the displayed reset time. People on the same public IP share the visitor allowance. |
| A local episode stops after a reload | A server restart clears in-memory episode progress. Start a new episode and keep the signing key stable. |
| Vercel returns 503 | Check both Upstash REST variables, database availability, and the signing key in the deployed environment. Redeploy after editing variables. |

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

## Deploy to Vercel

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

### Web Analytics

To track visits to the landing page and studio, enable **Web Analytics** in the Vercel project and redeploy. The integration runs on `.vercel.app` hosts and skips localhost. See [setup and verification](docs/operations.md#vercel-web-analytics) for custom domains and troubleshooting.

## Deployment checks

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

## License

You can fork, modify, redistribute, and use this project commercially under the [custom license](LICENSE). Keep the copyright and permission notices in copies or substantial portions of the software.

**Give visible credit when publishing.** For a public fork or distribution, include the credit and repository URL in the README, documentation, or credits. For a public app or hosted service, also show the credit and link in the app’s footer, About page, or credits screen.

> Based on [Dead Internet Podcast](https://github.com/DS-73/Dead-Internet-Podcast) by DS-73

Private use and publishing generated podcast episodes require no public credit.

For your own deployment, [configure your own API keys](#run-locally). Third-party services and dependencies have their own terms.
