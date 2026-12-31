# System architecture

[Documentation](README.md) · [API](api.md) · [Security and state](security.md)

## Runtime components

```mermaid
flowchart LR
    Browser["Browser or CLI"]
    subgraph Server["FastAPI worker"]
        Routes["main.py · HTTP and static assets"]
        Admission["episodes.py · claims and pacing"]
        Writing["podcast.py · signatures and prompts"]
        Router["providers.py · chat routing"]
        Speech["speech.py · audio and timings"]
        Guards["cooldowns.py and speech_quota.py"]
    end
    Browser <-->|"HTTPS in production"| Routes
    Routes --> Admission
    Routes --> Writing
    Writing --> Router
    Routes --> Speech
    Router --> Guards
    Speech --> Guards
    Guards --> Store[("Upstash Redis")]
    Admission --> Store
    Router --> Gemini["Gemini chat"]
    Router --> Groq["Groq chat and Safeguard"]
    Speech --> TTS["Gemini speech"]
    Speech --> Edge["Microsoft via edge-tts"]
```

[FastAPI](../app/main.py) serves the landing page, studio, static assets, and two JSON endpoints from the same origin. The browser talks only to the app for generation and speech. Provider credentials stay on the server. The CLI uses the same API with text and speech combined.

Each worker holds request data in memory while it runs. Shared storage carries admission, replay, pacing, and provider limits across workers. A single local process can substitute in-memory maps. Neither path requires a media directory, background worker, or transcript database.

## How the studio overlaps work

```mermaid
sequenceDiagram
    participant UI as Studio
    participant API as FastAPI
    participant DB as Episode store
    participant LLM as Moderation and writing
    participant Voice as Speech engines
    UI->>API: POST /api/turn with draft header and empty history
    API->>DB: Reserve visitor and site slots, claim turn 1
    API->>LLM: Check topic, then generate A
    API-->>UI: Episode ID and signed draft A
    par Finalize the first line
        UI->>API: POST /api/speech with draft A
        API->>DB: Consume speech position 1 once
        API->>Voice: Synthesize A
        API-->>UI: Final A signature, audio or text, timings
        UI->>UI: Begin playback or timed reading
    and Prepare the next line
        UI->>UI: Wait until seven seconds from prior start
        UI->>API: POST /api/turn with draft A in history
        API->>DB: Claim turn 2 if pace allows
        API->>LLM: Check transcript, then generate B
        API-->>UI: Signed draft B
    end
    UI->>API: POST /api/speech with final A and draft B
    API->>DB: Consume speech position 2 once
    API->>Voice: Synthesize B using the signed fallback state
    API-->>UI: Final B signature and playback data
```

Writing B needs A’s words. Speaking B also needs the result of A’s speech attempt. Separating these dependencies lets the next writer start during slow synthesis without racing the decision to switch voices. The seven-second gate applies to accepted writing starts. Playback length and speech latency can make the actual gap longer.

A draft can be the final history entry for another draft request. Speech requires finalized prior entries. The API checks the signed draft again before consuming its one-use speech slot. In combined mode, the server performs both steps inside one request and returns a final signature directly.

## Ownership and failure boundaries

| Owner | State | Lifetime and recovery |
| --- | --- | --- |
| Browser tab | Topic, chosen pair, signed lines, upcoming audio, transcript | Refresh loses the active session. There is no resume endpoint. |
| Worker | Validated request, prompts, provider responses, encoded clip | Discarded after the request. Failed writing attempts trigger claim rollback when possible. |
| Episode store | Visitor and site windows, episode position, pacing, used speech positions | Expires independently of the browser. Stop does not refund an admitted episode. |
| Provider guards | Chat cooldowns, speech counters, speech cooldown | Shared between episodes in Redis. The signed speech fallback decision belongs to one episode. |
| External services | Chat input or one spoken line and its delivery settings | Provider processing and retention policies apply. |

A safety rejection ends generation. If no classifier can decide, generation also stops. An audio failure can still produce a usable signed line. An ambiguous network failure after a successful claim is different because the server cannot reconstruct a missing response. See [recovery by HTTP status](api.md#errors-and-recovery).
