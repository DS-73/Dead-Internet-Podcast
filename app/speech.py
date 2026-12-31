import asyncio
import base64
import io
import logging
import re
import os
import time
import wave
from contextlib import aclosing
from typing import Protocol

import edge_tts
import httpx
from pydantic import BaseModel, Field

from . import speech_quota
from .cooldowns import retry_delay
from .podcast import SignedTurn

logger = logging.getLogger("uvicorn.error")
EDGE_TIMEOUT = 12
EDGE_BACKOFF = 0.35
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


def voice_label(voice):
    return voice if re.fullmatch(r"[A-Za-z]{2}-[A-Za-z]{2}-[A-Za-z]+Neural|[A-Za-z]{2,24}", voice) else "custom"


def log_failure(provider, host, voice, start, error, attempt=1):
    safe_voice = voice_label(voice)
    status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else "-"
    logger.warning("TTS provider=%s host=%s voice=%s attempt=%d elapsed_ms=%d exception=%s status=%s",
                   provider, host, safe_voice, attempt, (time.monotonic() - start) * 1000,
                   type(error).__name__, status)


class EdgeSpeech:
    def __init__(self):
        self.voices = {host: os.getenv(f"HOST_{host}_VOICE") or default
                       for host, default in DEFAULT_VOICES.items()}

    async def synthesize(self, host: str, text: str) -> tuple[bytes, list[WordTiming]]:
        primary = self.voices[host]
        # Andrew's multilingual endpoint sometimes closes before any audio.
        # Use the English Andrew variant on retry without adding another wait.
        backup = "en-US-AndrewNeural" if host == "B" and primary == DEFAULT_VOICES["B"] else primary
        for attempt, voice in enumerate((primary, backup), start=1):
            start = time.monotonic()
            try:
                audio, words = await asyncio.wait_for(self._attempt(voice, text), EDGE_TIMEOUT)
                logger.info("TTS provider=edge host=%s voice=%s attempt=%d elapsed_ms=%d audio_bytes=%d",
                            host, voice_label(voice), attempt, (time.monotonic() - start) * 1000, len(audio))
                return audio, words
            except Exception as exc:
                log_failure("edge", host, voice, start, exc, attempt)
                if attempt == 2:
                    raise SpeechUnavailable from None
                await asyncio.sleep(EDGE_BACKOFF)

    @staticmethod
    async def _attempt(voice, text):
        # Each attempt owns its connection and buffers. Never reuse partial audio.
        stream = edge_tts.Communicate(text, voice, boundary="WordBoundary",
                                      connect_timeout=5, receive_timeout=9, max_retries=0)
        audio = bytearray()
        words = []
        async with aclosing(stream.stream()) as events:
            async for event in events:
                if event["type"] == "audio":
                    audio.extend(event["data"])
                elif event["type"] == "WordBoundary":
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
        audio, words = await asyncio.wait_for(engine.synthesize(turn.host, turn.text), 45)
        return SpokenTurn(**turn.model_dump(), audio_mime="audio/wav" if audio.startswith(b"RIFF") else "audio/mpeg",
                          audio_base64=base64.b64encode(audio).decode("ascii"),
                          word_timings=words)
    except Exception as exc:
        logger.info("TTS provider=text host=%s reason=%s", turn.host, type(exc).__name__)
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
                    response.raise_for_status()
                encoded = next(part["data"] for step in response.json()["steps"]
                               if step["type"] == "model_output" for part in step["content"]
                               if part["type"] == "audio")
                audio = base64.b64decode(encoded, validate=True)
                if len(audio) > 3_000_000:
                    raise SpeechUnavailable
                return audio, estimate_words(audio, text)
            except Exception:
                await speech_quota.block(client, delay)
                raise


class PodcastSpeech:
    def __init__(self, delivery: str | None = None):
        self.delivery = delivery
        self.fallback_active = False

    async def synthesize(self, host, text):
        provider = os.getenv("TTS_PROVIDER", "gemini").lower()
        if provider == "gemini" and not self.fallback_active:
            start = time.monotonic()
            try:
                result = await GeminiSpeech(self.delivery).synthesize(host, text)
                logger.info("TTS host=%s provider=gemini tts_fallback_active=false", host)
                return result
            except Exception as exc:
                self.fallback_active = True
                voice = os.getenv(f"GEMINI_TTS_VOICE_{host}") or GEMINI_VOICES[host]
                log_failure("gemini", host, voice, start, exc)
        if provider in ("gemini", "edge"):
            logger.info("TTS host=%s provider=edge tts_fallback_active=%s",
                        host, str(self.fallback_active).lower())
            return await EdgeSpeech().synthesize(host, text)
        raise SpeechUnavailable
