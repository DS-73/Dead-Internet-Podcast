import json
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app.main import app
from app.providers import SAFEGUARD
from app.cooldowns import _local


def reply(value):
    return httpx.Response(200, request=httpx.Request("POST", "https://example.org"),
                          json={"choices": [{"finish_reason": "stop", "message": {
                              "content": json.dumps(value)}}]})


safe = reply({"allowed": True})
speech = reply({"sentences": ["What makes rain smell so good?", "Let's find out."]})


@patch.dict("os.environ", GROQ_API_KEY="test", GEMINI_API_KEY="google", VERCEL="",
            HISTORY_SIGNING_KEY="test-secret", GEMINI_MODEL="", GROQ_MODEL="")
@patch("httpx.AsyncClient.post")
class PodcastTests(unittest.TestCase):
    client = TestClient(app)

    def setUp(self):
        _local.clear()
        mock = patch("app.speech.EdgeSpeech.synthesize", return_value=(
            b"mp3", [{"word": "Hello", "start_ms": 0, "end_ms": 100}]
        ))
        self.speech = mock.start()
        self.addCleanup(mock.stop)

    def turn(self, history):
        return self.client.post("/api/turn", json={"topic": "Rain", "history": history})

    def test_episode(self, post):
        post.side_effect = [safe, speech] * 10
        history = []
        for i, host in enumerate("AB" * 5):
            response = self.turn(history)
            self.assertEqual(response.status_code, 200)
            check, generation = [c.kwargs["json"] for c in post.call_args_list[-2:]]
            self.assertEqual(check["model"], SAFEGUARD)
            self.assertEqual(check["reasoning_effort"], "low")
            self.assertEqual(generation["reasoning_effort"], "minimal")
            self.assertEqual(generation["model"], "gemini-3.1-flash-lite")
            for body in (check, generation):
                self.assertEqual(json.loads(body["messages"][1]["content"])["history"],
                                 [{"host": t["host"], "text": t["text"]} for t in history])
            prompt = generation["messages"][0]["content"]
            self.assertIn("Host " + host, prompt)
            if i == 8:
                self.assertIn("Begin wrapping up", prompt)
            if i == 9:
                self.assertIn("goodbye", prompt)
            self.assertEqual(response.json()["host"], host)
            history.append(response.json())
        self.assertEqual(self.turn(history).status_code, 422)
        self.assertEqual(post.call_count, 20)

    def test_invalid_history(self, post):
        for entry in ({"host": "B"}, {"role": "system"}, {"text": "Hi. [Laughs]"},
                      {"text": "Hello! **Welcome**."}, {"text": "Hi! Hello 🐈."}):
            turn = {"signature": "0" * 64, "host": "A", "text": "Hello. Welcome.", **entry}
            self.assertEqual(self.turn([turn]).status_code, 422)
        post.assert_not_called()

    def test_invalid_speech(self, post):
        bad = reply({"sentences": ["Hello!", "[Laughs]"]})
        post.side_effect = [safe, bad, bad]
        self.assertEqual(self.turn([]).status_code, 502)

    def test_format_retry(self, post):
        post.side_effect = [safe, reply({"sentences": ["Hi!", "🐈"]}), speech]
        result = self.turn([])
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["host"], "A")
        self.assertEqual(post.call_count, 3)

    def test_typography_round_trip(self, post):
        post.side_effect = [safe, reply({"sentences": [
            "Here’s a clue: low‑frequency vibrations.", "Is that 100% certain?"
        ]}), safe, speech]
        first = self.turn([])
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.turn([first.json()]).status_code, 200)

    def test_forced_gemini_failure(self, post):
        for failure in (httpx.Response(429, headers={"Retry-After": "30"}),
                        httpx.ReadTimeout("timeout"), httpx.Response(503)):
            with self.subTest(failure=failure):
                _local.clear()
                post.reset_mock()
                post.side_effect = [safe, failure, speech, safe, speech]
                with self.assertLogs("uvicorn.error", "INFO") as logs:
                    first = self.turn([])
                self.assertEqual(first.status_code, 200)
                self.assertIn("provider=groq", logs.output[0])
                self.assertEqual(self.turn([first.json()]).status_code, 200)
                models = [c.kwargs["json"]["model"] for c in post.call_args_list]
                self.assertEqual(models, [SAFEGUARD, "gemini-3.1-flash-lite",
                                          "openai/gpt-oss-120b", SAFEGUARD, "openai/gpt-oss-120b"])
                primary, backup = post.call_args_list[1:3]
                self.assertEqual(primary.kwargs["json"]["messages"], backup.kwargs["json"]["messages"])
                self.assertIn("googleapis.com", primary.args[0])
                self.assertIn("groq.com", backup.args[0])

    def test_moderation(self, post):
        post.side_effect = [reply({"allowed": False}), httpx.ReadTimeout("timeout"),
                            safe, speech]
        self.assertEqual(self.turn([]).status_code, 400)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(self.turn([]).status_code, 200)
        self.assertIn("googleapis.com", post.call_args_list[2].args[0])

    def test_fail_closed(self, post):
        post.side_effect = [reply({"allowed": "true"}), httpx.Response(500)]
        self.assertEqual(self.turn([]).status_code, 429)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(self.turn([]).status_code, 429)
        self.assertEqual(post.call_count, 2)

    def test_both_limited(self, post):
        post.side_effect = [safe, httpx.Response(429, text="GenerateRequestsPerDay"),
                            httpx.Response(429, headers={"Retry-After": "12.2"})]
        result = self.turn([])
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.headers["retry-after"], "13")
        self.assertGreater(_local["gemini"][0] - _local["groq"][0], 3500)

    def test_tampering(self, post):
        post.side_effect = [safe, speech]
        first = self.turn([]).json()
        first.pop("audio_base64")
        first.pop("word_timings")
        result = self.client.post("/api/turn", json={"topic": "Sun", "history": [first]})
        self.assertEqual(result.status_code, 400)
        first["text"] = "Another topic. Hello."
        self.assertEqual(self.turn([first]).status_code, 400)
        self.assertEqual(post.call_count, 2)

    def test_upstash(self, post):
        def redis(value):
            return httpx.Response(200, json={"result": value},
                                  request=httpx.Request("POST", "https://redis.example"))
        post.side_effect = [redis(-2), safe, redis(-2), httpx.Response(429),
                            redis(5), redis(-2), speech, redis(-2), safe, redis(4),
                            redis(-2), speech]
        with patch.dict("os.environ", VERCEL="1", UPSTASH_REDIS_REST_URL="https://redis.example",
                        UPSTASH_REDIS_REST_TOKEN="redis"):
            first = self.turn([])
            self.assertEqual(self.turn([first.json()]).status_code, 200)
        self.assertEqual(post.call_args_list[4].kwargs["json"][0], "EVAL")
        self.assertEqual(_local, {})
        for call in post.call_args_list:
            if call.args[0] == "https://redis.example":
                self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer redis")
                self.assertNotIn("Rain", str(call.kwargs["json"]))

    def test_backoff_and_recovery(self, post):
        post.side_effect = [safe, httpx.Response(500), speech,
                            safe, httpx.Response(500), speech, safe, speech]
        with patch("app.cooldowns.time", autospec=True) as clock:
            clock.monotonic.return_value = 1000
            self.turn([])
            self.assertEqual(_local["gemini"][0], 1005)
            clock.monotonic.return_value = 1006
            self.turn([])
            self.assertEqual(_local["gemini"][0], 1016)
            clock.monotonic.return_value = 1017
            self.assertEqual(self.turn([]).status_code, 200)
            self.assertIn("googleapis.com", post.call_args.args[0])

    def test_speech_failure_continues(self, post):
        post.side_effect = [safe, speech, safe, speech]
        self.speech.side_effect = [TimeoutError(), (b"mp3", [
            {"word": "What", "start_ms": 0, "end_ms": 100}
        ])]
        first = self.turn([]).json()
        self.assertIsNone(first["audio_base64"])
        self.assertEqual(first["word_timings"], [])
        second = self.turn([first]).json()
        self.assertEqual(second["host"], "B")
        self.assertEqual(second["audio_base64"], "bXAz")
        self.assertEqual(second["word_timings"][0]["word"], "What")

    def test_spoken_limits(self, post):
        long_line = reply({"sentences": ["Really?", " ".join(["word"] * 44) + "."]})
        short_line = reply({"sentences": ["Really?", " ".join(["word"] * 43) + "."]})
        post.side_effect = [safe, long_line, safe, long_line, short_line]
        first = self.turn([]).json()
        self.assertEqual(len(first["text"].split()), 45)
        second = self.turn([first]).json()
        self.assertEqual(len(second["text"].split()), 44)

    def test_stock_phrases(self, post):
        for line in ("Welcome listeners!", "We're diving into cats.", "Imagine a cat."):
            post.side_effect = [safe, reply({"sentences": [line, "Really?"]}), speech]
            self.assertNotIn(line, self.turn([]).json()["text"])
