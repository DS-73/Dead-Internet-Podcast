"""Exercise the speech adapter with fixed lines, without spending LLM quota."""
import asyncio
import json
import tempfile
from pathlib import Path

from dotenv import load_dotenv

from app.speech import EdgeSpeech


async def main():
    load_dotenv()
    folder = Path(tempfile.mkdtemp(prefix="dead-internet-"))
    print(folder, flush=True)
    engine = EdgeSpeech()
    for host, text in (
        ("A", "My cat purred the whole way to the vet. Wasn't he scared?"),
        ("B", "Hmm, he might've been. Cats can purr when they're nervous, too."),
    ):
        audio, words = await asyncio.wait_for(engine.synthesize(host, text), 15)
        assert all(0 <= w.start_ms < w.end_ms for w in words)
        assert all(a.start_ms <= b.start_ms for a, b in zip(words, words[1:]))
        clip = folder / f"{host}-{engine.voices[host]}.mp3"
        clip.write_bytes(audio)
        clip.with_suffix(".json").write_text(json.dumps([w.model_dump() for w in words], indent=2))
        print(f"{clip.name} ({len(words)} words, {words[-1].end_ms} ms)")


if __name__ == "__main__":
    asyncio.run(main())
