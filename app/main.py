import hmac
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .episodes import Episode
from .podcast import Conversation, SignedTurn, next_turn, sign_turn, verify_history
from .speech import PodcastSpeech, SpokenTurn, render

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Dead Internet Podcast")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", response_class=FileResponse)
def home():
    return FileResponse(STATIC_DIR / "start.html")


@app.get("/studio", response_class=FileResponse)
def studio():
    return FileResponse(STATIC_DIR / "index.html")


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    fields = {err["loc"][1] for err in exc.errors() if len(err["loc"]) > 1}
    if "topic" in fields:
        message = "Please enter a topic between 1 and 300 characters."
    elif "history" in fields:
        message = "Check your episode history. Each episode has at most ten turns."
    else:
        message = "Please check your choices and start a new episode."
    return JSONResponse({"detail": message}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    return JSONResponse({"detail": "The studio is temporarily unavailable. Please try again later."},
                        status_code=500)


class EpisodeTurn(SpokenTurn):
    episode_id: str


class Draft(SignedTurn):
    episode_id: str


class SpeechRequest(Conversation):
    turn: SignedTurn


@app.post("/api/turn")
async def generate_turn(conversation: Conversation, request: Request) -> EpisodeTurn | Draft:
    pipeline = request.headers.get("X-Turn-Mode") == "draft"
    episode = Episode(request, conversation)
    fallback = verify_history(conversation, episode.token, allow_draft=pipeline)
    await episode.claim()
    try:
        turn = await next_turn(conversation, episode.token, fallback)
    except Exception:
        await episode.claim(undo=True)
        raise
    if pipeline:
        turn.signature = sign_turn(conversation, episode.token + ":draft", turn, fallback=False)
        return Draft(**turn.model_dump(), episode_id=episode.token)
    return await speak(conversation, episode, turn, fallback)


@app.post("/api/speech")
async def synthesize_turn(conversation: SpeechRequest, request: Request) -> EpisodeTurn:
    episode = Episode(request, conversation, speech=True)
    fallback = verify_history(conversation, episode.token)
    turn = conversation.turn
    expected = sign_turn(conversation, episode.token + ":draft", turn, fallback=False)
    if turn.host != "AB"[episode.n % 2] or not hmac.compare_digest(turn.signature, expected):
        raise HTTPException(400, "This line changed. Please restart the episode.")
    await episode.claim_speech()
    turn.signature = sign_turn(conversation, episode.token, turn, fallback)
    return await speak(conversation, episode, turn, fallback)


async def speak(conversation, episode, turn, fallback):
    preset = conversation.personality(turn.host)
    engine = PodcastSpeech(preset.delivery if preset else None)
    engine.fallback_active = fallback
    spoken = await render(turn, engine)
    if engine.fallback_active and not fallback:
        # Sign the transition even when Edge also failed and only text survived.
        spoken.signature = sign_turn(conversation, episode.token, turn, fallback=True)
    return EpisodeTurn(**spoken.model_dump(), episode_id=episode.token)
