"""Compare identical lines through each provider. No server, files or LLM required."""
import argparse
import asyncio
import shutil
import subprocess
import sys

from dotenv import load_dotenv

from app.speech import EdgeSpeech, GeminiSpeech

LINES = (
    ("A", "My cat purred the whole way to the vet. Wasn't he scared?"),
    ("B", "Hmm, he might've been. Cats can purr when they're nervous, too."),
)


async def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Generate and validate without playback")
    parser.add_argument("--edge-only", action="store_true", help="Skip Gemini entirely")
    parser.add_argument("--host", choices=("A", "B"), help="Only test this host")
    args = parser.parse_args()
    if not args.check and not shutil.which("ffplay"):
        sys.exit("Install ffplay for playback, or use --check to test without sound.")
    engines = [("Edge", EdgeSpeech())]
    if not args.edge_only:
        engines.insert(0, ("Gemini", GeminiSpeech()))
    failed = False
    for name, engine in engines:
        print(name, flush=True)
        for host, text in LINES:
            if args.host and host != args.host:
                continue
            try:
                audio, words = await asyncio.wait_for(engine.synthesize(host, text), 28)
                if not audio or not words or any(w.end_ms <= w.start_ms for w in words):
                    raise ValueError
            except Exception:
                print(f"  {host} unavailable. Check configuration, quota or connection.")
                failed = True
                continue
            print(f"  {host}  {len(words)} words  {words[-1].end_ms} ms", flush=True)
            if not args.check:
                player = subprocess.run(
                    ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-i", "pipe:0"],
                    input=audio, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                if player.returncode:
                    sys.exit("Playback failed. Check your audio output or use --check.")
    return int(failed)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
