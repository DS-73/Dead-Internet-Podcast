import os
import re
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from fastapi.testclient import TestClient

from app.main import app


class StudioTests(unittest.TestCase):
    def test_analytics_loader(self):
        with TestClient(app) as client:
            for path in ("/", "/studio"):
                with self.subTest(path=path):
                    page = client.get(path).text
                    self.assertEqual(page.count('src="/static/analytics.js"'), 1)
                    self.assertNotIn("/_vercel/insights/script.js", page)
            self.assertEqual(client.get("/static/analytics.js").status_code, 200)

    def test_public_credit(self):
        with TestClient(app) as client:
            for path in ("/", "/studio"):
                with self.subTest(path=path):
                    self.assertRegex(
                        client.get(path).text,
                        r'<a [^>]*href="https://github.com/DS-73/Dead-Internet-Podcast"'
                        r'[^>]*>Dead Internet Podcast by DS-73</a>',
                    )

    def test_direct_navigation(self):
        for vercel in ("", "1"):
            with self.subTest(vercel=vercel), patch.dict(os.environ, VERCEL=vercel):
                with TestClient(app) as client:
                    self.assertIn('href="/studio"', client.get("/").text)
                    page = client.get("/studio")
                    self.assertEqual(page.status_code, 200)
                    assets = set(re.findall(r'(?:href|src)="(/static/[^"]+)"', page.text))
                    self.assertGreaterEqual(len(assets), 5)
                    for url in assets:
                        asset = client.get(url)
                        self.assertEqual(asset.status_code, 200, url)
                        kind = asset.headers["content-type"]
                        self.assertNotIn("<!doctype html", asset.text.lower(), url)
                        if ".css" in url:
                            self.assertIn("text/css", kind)
                            self.assertIn(":root", asset.text)
                            self.assertIn(".stage", asset.text)
                        elif ".js" in url:
                            self.assertIn("javascript", kind)
                            if url.startswith("/static/studio.js"):
                                self.assertIn('fetch("/api/turn"', asset.text)
                        elif ".svg" in url:
                            self.assertIn("image/svg+xml", kind)
                            self.assertEqual(ElementTree.fromstring(asset.content).tag,
                                             "{http://www.w3.org/2000/svg}svg")
