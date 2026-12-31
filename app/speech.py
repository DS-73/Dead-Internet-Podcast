import asyncio
import base64
import logging
import os
from typing import Protocol

import edge_tts
from pydantic import BaseModel, Field

from .podcast import SignedTurn

DEFAULT_VOICES = {"A": "en-IN-NeerjaExpressiveNeural", "B": "en-IN-PrabhatNeural"}


def speaker_pause(audio: bytearray, end_ms: int) -> bytes:
    # Edge's 24 kHz, 48 kbps MPEG-2 Layer III frames last 24 ms each.
    # Keep a short release after the last word. Leave unknown encodings intact.
    size = 144
    stop = ((end_ms + 350 + 23) // 24) * size
    if (0 < len(audio) - stop < 6000 and len(audio) % size == 0
            and all(audio[i:i+3] == bytes.fromhex("fff364") for i in range(0, len(audio), size))):
        return bytes(audio[:stop])
    return bytes(audio)


class WordTiming(BaseModel):
    word: str
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)


class SpokenTurn(SignedTurn):
    audio_base64: str | None = None
    word_timings: list[WordTiming] = Field(default_factory=list)


class SpeechEngine(Protocol):
    async def synthesize(self, host: str, text: str) -> tuple[bytes, list[WordTiming]]:
        """Return MP3 bytes and word boundaries relative to the start of the clip."""
        ...


class EdgeSpeech:
    def __init__(self):
        self.voices = {host: os.getenv(f"HOST_{host}_VOICE") or default
                       for host, default in DEFAULT_VOICES.items()}

    async def synthesize(self, host: str, text: str) -> tuple[bytes, list[WordTiming]]:
        stream = edge_tts.Communicate(text, self.voices[host], boundary="WordBoundary")
        audio = bytearray()
        words = []
        async for event in stream.stream():
            if event["type"] == "audio":
                audio.extend(event["data"])
            elif event["type"] == "WordBoundary":
                # Edge reports offsets and durations in 100-nanosecond ticks.
                start = event["offset"]
                words.append(WordTiming(
                    word=event["text"], start_ms=start // 10_000,
                    end_ms=(start + event["duration"]) // 10_000,
                ))
        if not audio or not words:
            raise ValueError("Incomplete speech stream")
        return speaker_pause(audio, words[-1].end_ms), words


async def render(turn: SignedTurn, engine: SpeechEngine) -> SpokenTurn:
    try:
        audio, words = await asyncio.wait_for(engine.synthesize(turn.host, turn.text), 15)
        return SpokenTurn(**turn.model_dump(), audio_base64=base64.b64encode(audio).decode("ascii"),
                          word_timings=words)
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning(
            "Speech unavailable for host %s (%s)", turn.host, type(exc).__name__
        )
        return SpokenTurn(**turn.model_dump())
