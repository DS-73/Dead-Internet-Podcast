import asyncio
import base64
import io
import logging
import re
import wave
import os
from typing import Protocol

import edge_tts
import httpx
from pydantic import BaseModel, Field

from . import speech_quota
from .cooldowns import retry_delay
from .podcast import SignedTurn

DEFAULT_VOICES = {"A": "en-US-AvaMultilingualNeural", "B": "en-US-AndrewMultilingualNeural"}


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
    audio_mime: str | None = None
    audio_base64: str | None = None
    word_timings: list[WordTiming] = Field(default_factory=list)


class SpeechEngine(Protocol):
    async def synthesize(self, host: str, text: str) -> tuple[bytes, list[WordTiming]]:
        """Return WAV or MP3 bytes and word boundaries relative to the start of the clip."""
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
        audio, words = await asyncio.wait_for(engine.synthesize(turn.host, turn.text), 32)
        return SpokenTurn(**turn.model_dump(), audio_mime="audio/wav" if audio.startswith(b"RIFF") else "audio/mpeg",
                          audio_base64=base64.b64encode(audio).decode("ascii"),
                          word_timings=words)
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning(
            "Speech unavailable for host %s (%s)", turn.host, type(exc).__name__
        )
        return SpokenTurn(**turn.model_dump())


GEMINI_VOICES = {"A": "Zephyr", "B": "Puck"}
STYLES = {
    "A": "Enthusiastic podcaster. Warm, lively, and quick to laugh.",
    "B": "Relaxed, witty, and skeptical. Bring energy to disagreements.",
}
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"


class SpeechUnavailable(Exception):
    """Safe to report without exposing upstream details."""


def estimate_words(audio, text):
    with wave.open(io.BytesIO(audio)) as clip:
        rate = clip.getframerate()
        if clip.getnchannels() != 1 or clip.getsampwidth() != 2 or rate != 24000:
            raise SpeechUnavailable
        samples = memoryview(clip.readframes(clip.getnframes())).cast("h")
    # Ignore quiet padding, then distribute the spoken interval by word length
    # with extra room for natural breaks at punctuation.
    first = next((i for i, sample in enumerate(samples) if abs(sample) > 180), None)
    if first is None:
        raise SpeechUnavailable
    last = next(i for i in range(len(samples)-1, -1, -1) if abs(samples[i]) > 180)
    start = first * 1000 // rate
    duration = (last + 1) * 1000 // rate - start
    tokens = text.split()
    if duration < len(tokens) * 10:
        raise SpeechUnavailable
    weights = []
    for token in tokens:
        word = token.rstrip('.,?!:;”"')
        punctuation = token[len(word):]
        pause = 4 if any(c in punctuation for c in ".!?") else 2 if punctuation else 0
        weights.append(3 + min(12, len(word)) + pause)
    total = sum(weights)
    elapsed = 0
    result = []
    for token, weight in zip(tokens, weights):
        result.append(WordTiming(word=token, start_ms=start + duration * elapsed // total,
                                 end_ms=start + duration * (elapsed + weight) // total))
        elapsed += weight
    return result


class GeminiSpeech:
    def __init__(self, delivery: str | None = None):
        self.delivery = delivery

    async def synthesize(self, host, text):
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise SpeechUnavailable
        voice = os.getenv(f"GEMINI_TTS_VOICE_{host}") or GEMINI_VOICES[host]
        style = self.delivery or os.getenv(f"GEMINI_TTS_STYLE_{host}") or STYLES[host]
        payload = {
            "model": "gemini-3.8-flash-lite-tts",
            "store": False,
            "input": [{"type": "user_input", "content": [{
                "type": "text", "text": text,
                "annotations": [{"type": "speech_metadata", "style": style}],
            }]}],
            "response_format": {"type": "audio", "mime_type": "audio/wav", "sample_rate": 24000},
            "generation_config": {"speech_config": [{"voice": voice}]},
        }
        async with httpx.AsyncClient(timeout=10) as client:
            if not await speech_quota.reserve(client):
                raise SpeechUnavailable
            delay = 30
            try:
                response = await asyncio.wait_for(client.post(
                    ENDPOINT, headers={"x-goog-api-key": key}, json=payload
                ), 12)
                if not response.is_success:
                    delay = max(delay, retry_delay(response))
                    if response.status_code in (401, 403):
                        delay = max(delay, 300)
                    if re.search(r"daily|per[ _-]*day|\brpd\b|requests/day", response.text, re.I):
                        delay = max(delay, speech_quota.until_reset())
                    raise SpeechUnavailable
                encoded = next(part["data"] for step in response.json()["steps"]
                               if step["type"] == "model_output" for part in step["content"]
                               if part["type"] == "audio")
                audio = base64.b64decode(encoded, validate=True)
                if len(audio) > 3_000_000:
                    raise SpeechUnavailable
                return audio, estimate_words(audio, text)
            except Exception:
                await speech_quota.block(client, delay)
                raise SpeechUnavailable from None


class PodcastSpeech:
    def __init__(self, delivery: str | None = None):
        self.delivery = delivery

    async def synthesize(self, host, text):
        provider = os.getenv("TTS_PROVIDER", "gemini").lower()
        if provider == "gemini":
            try:
                result = await GeminiSpeech(self.delivery).synthesize(host, text)
                logging.getLogger("uvicorn.error").info("Speech host=%s provider=gemini", host)
                return result
            except Exception:
                logging.getLogger("uvicorn.error").info("Gemini speech unavailable, trying Edge")
        if provider in ("gemini", "edge"):
            result = await asyncio.wait_for(EdgeSpeech().synthesize(host, text), 15)
            logging.getLogger("uvicorn.error").info("Speech host=%s provider=edge", host)
            return result
        raise SpeechUnavailable
