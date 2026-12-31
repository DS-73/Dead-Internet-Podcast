import base64
import io
import os
import unittest
import wave
from unittest.mock import patch

import httpx

from app import speech_quota
from app.podcast import SignedTurn
from app.speech import PodcastSpeech, render, WordTiming


def wav_reply():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as clip:
        clip.setparams((1, 2, 24000, 0, "NONE", ""))
        clip.writeframes(bytes(4800) + b"\x00\x10" * 24000 + bytes(4800))
    data = base64.b64encode(buf.getvalue()).decode()
    return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [
        {"type": "audio", "data": data}
    ]}]})


class SpeechTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"TTS_PROVIDER": "gemini", "GEMINI_API_KEY": "secret",
                                      "GEMINI_TTS_RPM": "3", "GEMINI_TTS_RPD": "10"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        for name, replacement in (("_counts", {}), ("_until", 0)):
            mock = patch.object(speech_quota, name, replacement)
            mock.start()
            self.addCleanup(mock.stop)
        post = patch("httpx.AsyncClient.post")
        self.post = post.start()
        self.addCleanup(post.stop)
        edge = patch("app.speech.EdgeSpeech.synthesize", return_value=(
            b"mp3", [WordTiming(word="Test", start_ms=0, end_ms=100)]))
        self.edge = edge.start()
        self.addCleanup(edge.stop)
        self.turn = SignedTurn(host="A", text="Hello there. Really?", signature="0"*64)

    async def test_gemini_styles_and_duration(self):
        self.post.return_value = wav_reply()
        for host, voice in (("A", "Zephyr"), ("B", "Puck")):
            turn = self.turn.model_copy(update={"host": host})
            result = await render(turn, PodcastSpeech())
            self.assertEqual(result.audio_mime, "audio/wav")
            self.assertEqual(result.signature, turn.signature)
            self.assertEqual(result.word_timings[0].start_ms, 100)
            self.assertEqual(result.word_timings[-1].end_ms, 1100)
            self.assertEqual([w.word for w in result.word_timings], turn.text.split())
            data = self.post.call_args.kwargs["json"]
            self.assertEqual(data["generation_config"]["speech_config"][0]["voice"], voice)
            self.assertFalse(data["store"])
            self.assertNotIn("secret", str(data))
        self.edge.assert_not_awaited()

    async def test_errors_skip_next_request(self):
        for failure in (httpx.Response(429, headers={"Retry-After": "90"}),
                        httpx.Response(403), httpx.Response(500), httpx.ReadTimeout("secret"),
                        httpx.Response(200, json={})):
            with self.subTest(failure=failure), patch.object(speech_quota, "_until", 0):
                speech_quota._counts.clear()
                self.post.reset_mock()
                self.post.side_effect = [failure]
                for _ in range(2):
                    result = await render(self.turn, PodcastSpeech())
                    self.assertEqual(result.audio_mime, "audio/mpeg")
                self.post.assert_awaited_once()

    async def test_daily_and_final_fallback(self):
        self.post.return_value = httpx.Response(429, text="RequestsPerDay secret")
        self.edge.side_effect = RuntimeError("secret")
        with patch.object(speech_quota, "until_reset", return_value=3600), \
                patch("app.speech_quota.time.monotonic", return_value=100):
            result = await render(self.turn, PodcastSpeech())
            self.assertEqual(speech_quota._until, 3700)
        self.assertIsNone(result.audio_base64)
        self.assertEqual(result.text, self.turn.text)
        self.assertNotIn("secret", result.model_dump_json())

    async def test_local_cap(self):
        os.environ["GEMINI_TTS_RPD"] = "1"
        self.post.return_value = wav_reply()
        await render(self.turn, PodcastSpeech())
        await render(self.turn, PodcastSpeech())
        self.post.assert_awaited_once()
        self.edge.assert_awaited_once()

    async def test_upstash_guard(self):
        os.environ.update(VERCEL="1", UPSTASH_REDIS_REST_URL="https://redis.example",
                          UPSTASH_REDIS_REST_TOKEN="db-token")
        def redis(n):
            return httpx.Response(200, json={"result": n}, request=httpx.Request("POST", "https://redis.example"))
        self.post.side_effect = [redis(1), httpx.Response(429, request=httpx.Request("POST", "https://example.org")), redis(30), redis(0)]
        for _ in range(2):
            await render(self.turn, PodcastSpeech())
        self.assertEqual(self.edge.await_count, 2)
        self.assertEqual(self.post.await_count, 4)
        for i in (0, 2, 3):
            args = self.post.await_args_list[i].kwargs
            self.assertEqual(args["json"][0], "EVAL")
            self.assertNotIn("secret", str(args))
            self.assertNotIn(self.turn.text, str(args))

    async def test_preset_delivery_and_edge(self):
        from app.personalities import PRESETS
        self.post.side_effect = [wav_reply(), httpx.Response(429, request=httpx.Request("POST", "https://example.org"))]
        style = PRESETS["Deadpan pragmatist"].delivery
        engine = PodcastSpeech(style)
        result = await render(self.turn, engine)
        self.assertEqual(result.audio_mime, "audio/wav")
        content = self.post.call_args.kwargs["json"]["input"][0]["content"][0]
        self.assertEqual(content["annotations"][0]["style"], style)
        self.assertEqual(content["text"], self.turn.text)
        result = await render(self.turn, engine)
        self.assertEqual(result.audio_mime, "audio/mpeg")
        self.edge.assert_awaited_once_with(self.turn.host, self.turn.text)


class EdgeRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_andrew_stall_reopens_clean_stream(self):
        import asyncio
        from app.speech import EdgeSpeech

        closed = []

        async def stream():
            try:
                if not closed:
                    yield {"type": "audio", "data": b"partial"}
                    await asyncio.Event().wait()
                yield {"type": "audio", "data": b"complete"}
                yield {"type": "WordBoundary", "text": "Rain", "offset": 0, "duration": 1000000}
            finally:
                closed.append(True)

        with patch.dict(os.environ, HOST_B_VOICE="en-US-AndrewMultilingualNeural"), \
                patch("app.speech.edge_tts.Communicate") as connection, \
                patch("app.speech.EDGE_TIMEOUT", 0.05), patch("app.speech.EDGE_BACKOFF", 0), \
                self.assertLogs("uvicorn.error", level="WARNING") as logs:
            connection.return_value.stream.side_effect = stream
            audio, words = await EdgeSpeech().synthesize("B", "Rain")
            self.assertEqual(audio, b"complete")
            self.assertEqual(words[0].end_ms, 100)
            self.assertEqual([call.args[1] for call in connection.call_args_list],
                             ["en-US-AndrewMultilingualNeural", "en-US-AndrewNeural"])
            self.assertEqual(len(closed), 2)
            self.assertIn("host=B voice=en-US-AndrewMultilingualNeural", logs.output[0])
            self.assertIn("elapsed_ms=", logs.output[0])
            self.assertIn("TimeoutError", logs.output[0])

    async def test_andrew_two_failures_return_only_signed_text(self):
        turn = SignedTurn(host="B", text="It's raining. Really?", signature="1"*64)
        with patch.dict(os.environ, TTS_PROVIDER="edge"), patch("app.speech.EDGE_BACKOFF", 0), \
                patch("app.speech.EdgeSpeech._attempt", side_effect=TimeoutError("secret")) as attempt, \
                self.assertLogs("uvicorn.error", level="WARNING") as logs:
            result = await render(turn, PodcastSpeech())
            self.assertEqual(attempt.await_count, 2)
            self.assertNotIn("secret", str(logs.output))
            self.assertEqual(result.signature, turn.signature)
            self.assertEqual(result.text, turn.text)
            self.assertIsNone(result.audio_base64)
            self.assertEqual(result.word_timings, [])

    async def test_andrew_closed_before_audio(self):
        from edge_tts.exceptions import ConnectionClosedBeforeAudio
        from app.speech import EdgeSpeech
        audio = (b"mp3", [WordTiming(word="Rain", start_ms=0, end_ms=500)])
        with patch.dict(os.environ, HOST_B_VOICE="en-US-AndrewMultilingualNeural"), \
                patch("app.speech.EDGE_BACKOFF", 0), \
                patch.object(EdgeSpeech, "_attempt", side_effect=[
                    ConnectionClosedBeforeAudio("private"), audio]) as attempt, \
                self.assertLogs("uvicorn.error", "INFO") as logs:
            self.assertEqual(await EdgeSpeech().synthesize("B", "Rain"), audio)
            self.assertEqual(attempt.await_args.args, ("en-US-AndrewNeural", "Rain"))
            self.assertIn("audio_bytes=3", logs.output[-1])
            self.assertNotIn("private", str(logs.output))
