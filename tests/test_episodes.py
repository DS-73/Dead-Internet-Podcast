import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app import episodes
from app.main import app


class EpisodeTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"HISTORY_SIGNING_KEY": "test-only-key", "TTS_PROVIDER": "text"},
                         clear=True)
        env.start()
        self.addCleanup(env.stop)
        episodes._windows.clear()
        episodes._sessions.clear()
        clock = patch("app.episodes.time")
        self.clock = clock.start().monotonic
        self.clock.return_value = 100
        self.addCleanup(clock.stop)
        provider = patch("app.podcast.complete", new_callable=AsyncMock)
        self.complete = provider.start()
        self.addCleanup(provider.stop)
        self.complete.side_effect = lambda client, prompt, data, field, schema: (
            True if field == "allowed" else ["Rain is here.", "Can you smell it?"], "test")
        self.client = TestClient(app, client=("192.0.2.1", 5000))

    def start(self):
        return self.client.post("/api/turn", json={"topic": "Rain"})

    def test_visitor_and_expiry(self):
        for _ in range(3):
            self.assertEqual(self.start().status_code, 200)
        result = self.client.post("/api/turn", json={"topic": "Rain"},
                                  headers={"x-vercel-forwarded-for": "192.0.2.5"})
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.headers["X-Episode-Limit"], "daily")
        self.assertEqual(self.complete.await_count, 6)
        self.clock.return_value += 86400
        self.assertEqual(self.start().status_code, 200)

    def test_site_limit_and_continuation(self):
        first = self.start().json()
        for i in range(2, 10):
            visitor = TestClient(app, client=(f"192.0.2.{i}", 5000))
            response = visitor.post("/api/turn", json={"topic": "Rain"})
            self.assertEqual(response.status_code, 429 if i == 9 else 200)
        self.clock.return_value += 7
        self.assertEqual(self.client.post("/api/turn", json={
            "topic": "Rain", "history": [first]}).status_code, 200)

    def test_id_pacing_and_replay(self):
        first = self.start().json()
        body = {"topic": "Rain", "history": [{k: first[k] for k in ("host","text","signature")}]}
        self.assertEqual(self.client.post("/api/turn", json=body).status_code, 400)
        body["episode_id"] = first["episode_id"]
        other = TestClient(app, client=("192.0.2.2", 5000))
        self.assertEqual(other.post("/api/turn", json=body).status_code, 400)
        early = self.client.post("/api/turn", json=body)
        self.assertEqual(early.headers["Retry-After"], "7")
        self.clock.return_value += 7
        self.assertEqual(self.client.post("/api/turn", json=body).status_code, 200)
        self.assertEqual(self.client.post("/api/turn", json=body).status_code, 409)
        self.assertEqual(self.complete.await_count, 4)

    def test_refund_and_topic(self):
        os.environ["VISITOR_EPISODES_PER_DAY"] = "1"
        bad = self.client.post("/api/turn", json={"topic":"X"*301})
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn("XXX", bad.text)
        self.complete.side_effect = [(False, "test"), (True, "test"), (["Hello.", "Rain?"], "test")]
        self.assertEqual(self.start().status_code, 400)
        self.assertEqual(self.start().status_code, 200)
        self.assertEqual(self.start().status_code, 429)

    def test_vercel_fails_closed(self):
        os.environ["VERCEL"] = "1"
        self.assertEqual(self.start().status_code, 503)
        self.client.headers["x-vercel-forwarded-for"] = "203.0.113.8"
        self.assertEqual(self.start().status_code, 503)
        os.environ.update(UPSTASH_REDIS_REST_URL="https://redis.example",
                          UPSTASH_REDIS_REST_TOKEN="private-test-value")
        with patch("httpx.AsyncClient.post", side_effect=httpx.ReadTimeout("secret")) as redis:
            result = self.start()
            self.assertEqual(result.status_code, 503)
            self.assertNotIn("secret", result.text)
            self.assertNotIn("203.0.113.8", str(redis.call_args.kwargs["json"]))
        self.complete.assert_not_awaited()
        self.assertFalse(episodes._windows)

    def test_default_roles(self):
        self.start()
        self.assertIn("witty historian and storyteller", self.complete.await_args.args[1])
        self.assertNotIn("episode_id", self.complete.await_args.args[2])
