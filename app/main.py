from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .podcast import Conversation, next_turn
from .speech import EdgeSpeech, SpokenTurn, render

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


@app.post("/api/turn")
async def generate_turn(conversation: Conversation) -> SpokenTurn:
    turn = await next_turn(conversation)
    return await render(turn, EdgeSpeech())
