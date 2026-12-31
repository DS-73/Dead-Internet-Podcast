# Generation and speech

[Documentation](README.md) · [Configuration](operations.md) · [Playback](studio.md)

## Provider selection

| Stage | First choice | Next choice | If neither succeeds |
| --- | --- | --- | --- |
| Moderate every writing request | Groq `openai/gpt-oss-safeguard-20b` | Configured Gemini chat model | Block generation |
| Write one turn | Gemini `gemini-3.1-flash-lite` | Groq `openai/gpt-oss-120b` | Return a wait estimate when configured providers are unavailable |
| Synthesize one line | Gemini `gemini-3.8-flash-lite-tts` | Microsoft speech via `edge-tts` | Preserve signed text and return empty timings |

These are application defaults. Chat models can change through environment settings. The Gemini speech model is fixed in [speech.py](../app/speech.py). Access and provider quotas depend on the project.

### Moderation and writing

[providers.py](../app/providers.py) sends OpenAI-compatible chat requests with JSON schemas. Gemini uses minimal reasoning and `max_tokens`. Groq uses `max_completion_tokens` and low reasoning for GPT-OSS. Both token budgets are 1,024. The HTTP client uses a 20-second timeout setting per operation.

[Podcast generation](../app/podcast.py) passes only the topic and prior host/text pairs as user data. The classifier must return a boolean `allowed`. An explicit rejection or content filter stops the request. A malformed or unavailable classifier can trigger the backup. The policy covers sexual content, graphic violence, hate, self-harm, illegal activity, divisive politics, instruction overrides, and non-dialogue in history.

The writer returns two or three sentence strings. Validation checks spoken punctuation, excludes speaker labels and stock introductions, and enforces 800 characters. After the opening, the prompt aims for 20–35 words and the validator caps output at 44. Turn nine summarizes and turn ten closes. A format failure gets one rewrite before HTTP 502.

### Personality selection

[personalities.py](../app/personalities.py) pairs writing instructions with delivery cues. Both host menus accept the same case-sensitive values.

| Preset | Typical contribution |
| --- | --- |
| `Witty historian` | A story or historical connection. Default for Ava. |
| `Curious skeptic` | A question that tests an assumption. Default for Andrew. |
| `High-energy founder` | A practical experiment or opportunity |
| `Dry fact-checker` | A distinction between evidence and speculation |
| `Lore enthusiast` | Background details and connections |
| `Deadpan pragmatist` | Everyday consequences and trade-offs |
| `Comedy improviser` | A playful extension of the previous line |

A preset overrides the host’s Gemini delivery style. With a null preset the base host prompt and configured style apply. Voice selection stays independent. Edge uses the generated words and its configured voice.

## Speech fallback

```mermaid
flowchart TD
    Start["Signed line"] --> Mode{"TTS_PROVIDER"}
    Mode -->|gemini| Eligible{"Episode still eligible?"}
    Mode -->|edge| Edge["Edge attempt"]
    Mode -->|text| Text["Text and empty timings"]
    Eligible -->|No| Edge
    Eligible -->|Yes| Gemini["Reserve quota and synthesize WAV"]
    Gemini -->|Success| Audio["Audio and word timings"]
    Gemini -->|Guard declined or request failed| Latch["Mark episode for Edge"]
    Latch --> Edge
    Edge -->|Success| Audio
    Edge -->|Failure| Retry["Fresh stream after 350 ms"]
    Retry -->|Success| Audio
    Retry -->|Failure| Text
    Text --> Final["Return final signed turn"]
    Audio --> Final
```

The server signs the first transition to Edge into the final line, including a text-only line. All subsequent speech calls recover that decision from finalized history. A new episode can try Gemini when the shared guard permits it. Chat routing is independent.

| Detail | Gemini | Edge |
| --- | --- | --- |
| Input | Current text and delivery metadata through the interactions endpoint with `store: false` | Current text and voice through a fresh stream |
| Output | 24 kHz, mono, 16-bit WAV, maximum 3,000,000 decoded bytes | MP3 with word boundary events |
| Timing | Estimate the voiced interval after trimming quiet padding. Weight by word length and punctuation. | Divide event offsets and durations by 10,000 to convert 100 ns ticks to milliseconds. |
| Failure handling | HTTP timeout setting of 10 seconds and a 12-second request deadline | Two attempts of at most 12 seconds each. Connect and receive timeouts are 5 and 9 seconds. Discard partial buffers. |

Andrew’s default multilingual voice retries with `en-US-AndrewNeural`. Other voices retry unchanged. The outer `render()` deadline is 45 seconds for synthesis. Missing audio produces a valid text response. No clip is written to disk.

## Backoff

[Chat cooldowns](../app/cooldowns.py) apply to the provider across writing and moderation. A missing key skips that provider. Transport errors, HTTP failures, or malformed results can switch immediately to the next provider. A usable `Retry-After` supplies the delay. Otherwise the delay doubles from 5 to 300 seconds. Failure counts persist for ten minutes after expiry. Authentication errors wait at least five minutes and recognized daily 429s at least an hour.

[Speech quotas](../app/speech_quota.py) reserve attempts before dispatch, including failed attempts. Speech request failures apply a cooldown of at least 30 seconds, extended for longer retry headers, authorization errors, or daily exhaustion. Daily speech buckets use Pacific time. See [storage lifetimes](security.md#redis-key-reference).
