import unittest
from unittest.mock import Mock, patch

import httpx

from live import fetch_turn


class LiveTests(unittest.TestCase):
    @patch("live.time.sleep")
    def test_resume(self, sleep):
        client = Mock()
        client.post.side_effect = [
            httpx.Response(429, headers={"Retry-After": "14"}),
            httpx.Response(200, json={"host": "B", "text": "Hello. Welcome."}),
        ]
        history = [{"host": host, "text": "Hello. Welcome."} for host in "ABA"]
        self.assertEqual(fetch_turn(client, "Cats", history)["host"], "B")
        sleep.assert_called_once_with(14)
        self.assertEqual(client.post.call_args_list[0], client.post.call_args_list[1])

    @patch("live.time.sleep")
    def test_daily_limit(self, sleep):
        client = Mock()
        client.post.return_value = httpx.Response(429, headers={"Retry-After": "3600"})
        with self.assertRaises(SystemExit):
            fetch_turn(client, "Cats", [])
        sleep.assert_not_called()
