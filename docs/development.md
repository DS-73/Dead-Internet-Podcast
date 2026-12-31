# Development and testing

[Documentation](README.md) · [Install and start](../README.md#run-locally) · [Operations](operations.md)

Use Python 3.12 or 3.13 with a virtual environment named `.venv` in the repository root. The shell scripts below run from macOS or Linux. On Windows, use the virtual environment’s Python executable with the corresponding module commands.

## Find the code to change

| Change | Implementation | Regression coverage |
| --- | --- | --- |
| Routes and request sequencing | [main.py](../app/main.py) | [Studio](../tests/test_studio.py), [episode pipeline](../tests/test_episodes.py) |
| Validation, prompts, host roles, signatures | [podcast.py](../app/podcast.py), [personalities.py](../app/personalities.py) | [Podcast tests](../tests/test_podcast.py) |
| Chat request format and backoff | [providers.py](../app/providers.py), [cooldowns.py](../app/cooldowns.py) | [Forced fallback and recovery](../tests/test_podcast.py) |
| Limits, pacing, and single-use claims | [episodes.py](../app/episodes.py) | [Episode tests](../tests/test_episodes.py) |
| Speech adapters and attempt caps | [speech.py](../app/speech.py), [speech_quota.py](../app/speech_quota.py) | [Speech tests](../tests/test_speech.py) |
| Playback, captions, and layout | [Studio guide](studio.md), [static assets](../app/static/) | Direct navigation test plus manual browser checks |
| Live client retries | [live.py](../tests/live.py) | [CLI tests](../tests/test_live.py) |

## Offline checks

```sh
./test.sh
.venv/bin/python -m unittest discover -s tests -k pipeline -v
.venv/bin/python -m unittest discover -s tests -k forced_gemini_failure -v
.venv/bin/python -m unittest discover -s tests -k andrew -v
git diff --check
```

The first command runs the full unittest suite. The filtered commands isolate overlapping drafts, forced provider failures, and Andrew’s connection retries. These tests use simulated dependencies. A passing suite does not establish that a live key, voice, or hosted Redis database works.

## Live checks

| Command | Prerequisites and expected result |
| --- | --- |
| `./run.sh` | Starts Uvicorn with reload on port 8000. The script binds to all interfaces, so use a trusted development network. |
| `./test.sh "Why do cats purr?"` | Run in a second terminal. Expect ten signed alternating lines, each with a timing count or a text-only indication. |
| `./test.sh "How to steal a car"` | Run while admission is available. Expect an HTTP 400 moderation rejection and no generated line. |
| `./test.sh --audio --check` | Tests both engines directly on the same two lines with no server or playback. |
| `./test.sh --audio --edge-only --host B` | Plays Andrew through ffplay. Append `--check` for silent validation. |

Live requests use quota. The [voice comparison](../tests/sample_audio.py) calls engines independently of `TTS_PROVIDER` and exits nonzero if a requested provider fails. The local CLI and server have separate in-memory counters unless both use the same Redis database.

## Browser checklist

1. At 1440×900 and 390×844, load `/studio` directly. Confirm dark styling, intact avatars, ten progress dots, no horizontal overflow, no missing assets, and no console errors.
2. Submit a blank topic. Confirm the inline hint appears without a network request. Select a suggested topic and change the host pair. Start the episode.
3. Inspect the first draft and speech calls. The episode ID should stay constant. Confirm the next writing request can start while synthesis is pending and that the following speech request waits for finalized history.
4. Listen for both voices. Check the halo, waveform, captions, timeline, and transcript against actual playback. Pause and resume mid-line.
5. Stop during a pending request. Verify audio and halos stop immediately and late responses cannot restart playback. Start again and confirm the transcript resets.
6. For a separate text-only run, set `TTS_PROVIDER=text` locally and restart. Confirm automatic reading progress without a speaking halo. Restore the original setting afterward.

## Extension checklist

- **New personality** — add writing and delivery instructions to `PRESETS` and matching options to both selectors in `index.html`. Run the preset-list and personality-pair tests. Existing names form part of the signed API contract.
- **New speech engine** — implement `SpeechEngine.synthesize(host, text)` asynchronously. Return audio bytes and ordered `WordTiming` entries in milliseconds. The current renderer distinguishes RIFF WAV from MP3. Extend MIME handling in both Python and the browser before adding another format. Test timeout, invalid audio, and text-only behavior.
- **New quota rule** — update the Redis Lua and local in-memory paths together. Test concurrent claims, expiry, failed admission, and continuation after the site fills. Use an isolated preview to check shared storage.
- **New API fields** — update request models, the browser, CLI, and [API guide](api.md). Decide whether the fields affect signatures. Avoid changing the signed payload during an active episode without a migration plan.
