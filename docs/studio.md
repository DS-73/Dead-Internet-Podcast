# Studio frontend

[Documentation](README.md) · [Browser controller](../app/static/studio.js) · [API](api.md)

## Page structure

[The landing page](../app/static/start.html) links to `/studio`. [The studio markup](../app/static/index.html) loads a deferred classic script, [CSS](../app/static/style.css), and two SVG portraits using absolute `/static/` paths. Direct navigation works without a client router. There is no package installation or bundling step for the frontend.

The permanent dark palette uses `--canvas`, `--primary`, `--ava`, `--andrew`, and host halo variables. The audio visualizer reads computed colors. The external [Ava](../app/static/ava.svg) and [Andrew](../app/static/andrew.svg) images have independent SVG style scopes. Update their trim and glow colors alongside the CSS when changing the palette.

## One session in the browser

| Function | Responsibility |
| --- | --- |
| `form.onsubmit` | Validate the topic, capture the selected pair, clear the previous transcript, enable audio analysis from a gesture, and create a session with an AbortController. |
| `prepare()` | Send a draft request after the pacing delay. Check response identity and host order. Hold one draft for speech. |
| `queueSpeech()` | Finalize a draft against signed prior history. Schedule writing for the following line while synthesis runs. Allow one speech operation at a time. |
| `advance()` | Move the ready clip to current playback, append its finalized signature to history, select the host, and refill the queue. |
| `tick()` | Update playback time, the active progress dot, and captions. Pause suspends these updates. |
| `ended()` | Record the completed turn in the transcript and advance. |
| `finish()` | Invalidate the session, abort pending fetches, clear the timer, unload audio, switch off both halos, and restore controls. |

The current turn, one upcoming clip, and one later draft bound the queue. A finalized line enters signed history when selected for playback. The visible transcript gets it after playback completes. The difference explains why the Network panel can show a later turn than the transcript.

### Timing and accessibility

- The browser starts writing requests at least seven seconds apart in normal operation. Server pacing remains authoritative. Non-daily 429 responses get up to five retries with a shared 180-second wait budget per draft. A 502 gets one retry.
- Audio events control the active portrait. Web Audio supplies waveform and frequency data when available. The native player can continue without analysis.
- A 32 ms timer checks `audio.currentTime` against word start times. The caption panel rolls through 10 words at widths up to 520 px and 16 at larger widths. When token counts match it preserves original punctuation. Missing word timings show the full line.
- Text-only playback shows the full line for the larger of 3.5 seconds or 340 ms per word. Neither halo should glow. Reduced-motion preferences suppress optional animation.
- Pause keeps the queue and lets in-flight work finish. Resume can restore audio after an autoplay restriction. Stop or page exit aborts pending browser work. A provider may already have received the request.

Use the [browser checklist](development.md#browser-checklist) after changing controls, playback, colors, or layout.
