"""Run against the local server with a real provider key."""
import sys
import time

import httpx


def fetch_turn(client, topic, history, episode=None):
    remaining = 180
    retries = 0
    retried_format = False
    number = len(history) + 1
    while True:
        response = client.post("/api/turn", json={"topic": topic, "history": history, "episode_id": episode})
        if response.is_success:
            return response.json()
        if response.status_code == 429 and "X-Episode-Limit" not in response.headers and retries < 5:
            delay = max(int(response.headers.get("Retry-After", "15")), 2 ** retries)
            if delay <= remaining:
                print(f"Providers unavailable. Retrying turn {number} in {delay}s.", file=sys.stderr)
                time.sleep(delay)
                remaining -= delay
                retries += 1
                continue
        if response.status_code == 502 and not retried_format:
            retried_format = True
            print(f"Retrying turn {number} with the same history.", file=sys.stderr)
            continue
        sys.exit(f"Turn {number}: {response.status_code} {response.text}")


if __name__ == "__main__":
    topic = " ".join(sys.argv[1:]) or "Why does rain smell so good?"
    history = []
    episode = None
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=100) as client:
        for host in "AB" * 5:
            if history:
                time.sleep(7)
            turn = fetch_turn(client, topic, history, episode)
            episode = turn["episode_id"]
            assert turn["host"] == host and turn["signature"]
            print(f"{host}: {turn['text']}", flush=True)
            audio = turn["audio_base64"]
            words = turn["word_timings"]
            print(f"  {len(words)} word timings" if audio else "  Text only", flush=True)
            history.append({k: turn[k] for k in ("host", "text", "signature")})
