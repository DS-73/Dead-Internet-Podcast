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
| HISTORY_SIGNING_KEY | Stable random secret shared by all instances |
| UPSTASH_REDIS_REST_URL | Upstash HTTPS REST endpoint, required on Vercel |
| UPSTASH_REDIS_REST_TOKEN | Upstash REST token with write access, required on Vercel |

Restart after editing .env. Run the offline tests and start the server with

```sh
./test.sh
./run.sh
```

Open [the startup page](http://127.0.0.1:8000/), select **Enter studio**, and enter a topic. Start plays ten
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

## Listen to both hosts

Run `./test.sh --audio` from the project root. This standalone test needs
internet access but no running server or LLM keys. It sends two fixed lines to
Microsoft through [edge-tts](https://github.com/rany2/edge-tts), then prints a
temporary folder containing two MP3s and matching JSON timing files. On macOS
use Finder’s Go to Folder with the printed path. Delete the folder when done.

Host A defaults to Neerja Expressive (en-IN-NeerjaExpressiveNeural) and Host B to Prabhat
(en-IN-PrabhatNeural). Change HOST_A_VOICE and HOST_B_VOICE in
.env and restart to switch voices. List options with `.venv/bin/edge-tts --list-voices`.
Speed and pitch use Edge defaults. The adapter keeps about 350 ms after
the final word on standard Edge MP3 clips. Queue clips back to back.
After the opening, turns are limited to 44 words.
The API sends only the current spoken text to the speech service. The adapter
in app/speech.py implements SpeechEngine. To replace it, supply another
implementation in app/main.py returning MP3 bytes and word timings.

Each successful turn includes `audio_base64` (raw Base64 for audio/mpeg)
and `word_timings`, a list of objects with `word`, `start_ms`, and `end_ms`
relative to the clip. The server processes audio in memory. On failure or a
15-second timeout the signed text still returns with null audio and an empty
timing list. Continue to the next turn normally.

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

POST JSON to /api/turn starting with
`{"topic":"Why do cats purr?","history":[]}`. Append only host, text and signature
to history. Playback fields are ignored if present. Keep the topic unchanged. Stop after
ten turns. Each HMAC covers the topic and conversation through that turn.
Old unsigned histories must restart. A valid prefix can be replayed.

Topics allow 1–300 characters. History accepts up to nine alternating
turns beginning with A. Each turn contains two or three plain spoken sentences
up to 800 characters total. Invalid input returns 422. Changed history or
blocked content returns 400. Invalid speech gets one regeneration before 502.
Configuration or storage failures return 503. When all configured providers
are unavailable, 429 includes the earliest estimated wait in seconds in
both detail and Retry-After.

The CLI pauses two seconds between successful turns. It retries a 502 once
and waits through up to five 429 responses per turn with a three-minute total
wait budget. Keep the terminal open to preserve history.

## Vercel Hobby

Import the repository root. [Vercel detects FastAPI](https://vercel.com/docs/frameworks/backend/fastapi)
in app/main.py. Enable Vercel system environment variables so VERCEL=1 is set.
Configure the server variables above directly in Vercel, including the actual
Gemini key, and redeploy. Use the same signing secret across instances.

Local development keeps cooldowns in process memory. On Vercel the
[Upstash Redis REST API](https://upstash.com/docs/redis/features/restapi)
stores only expiring provider counters and cooldowns. If Upstash is unavailable
the server returns 503. No transcript files or server sessions are created.
Before allowing public access, consider usage controls to protect API quota.
