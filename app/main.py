"""
Elinity Quizzes - chat-delivered quiz feature.

A minimal FastAPI app that runs the Lumi quiz system prompt against an
OpenAI-compatible LLM (Groq Llama-3.3 by default). Streams replies to a simple
web chat UI. Designed to deploy anywhere (Docker / Render / Railway / Fly).
"""

import json
import os
import time

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI, RateLimitError
from pydantic import BaseModel

from app.prompt import build_system_prompt

load_dotenv()

API_KEY = os.getenv("GROQ_API_KEY") or os.getenv("LLM_API_KEY", "")
BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")

# Retry on rate limits, and cap how much chat history we resend each turn so
# token usage (and the chance of hitting the rate limit) stays bounded.
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "2"))
MAX_HISTORY_MESSAGES = int(os.getenv("MAX_HISTORY_MESSAGES", "24"))


def _retry_after(exc, default=8):
    """Best-effort parse of a provider 'retry-after' hint; fall back to default."""
    try:
        hdrs = getattr(getattr(exc, "response", None), "headers", {}) or {}
        val = hdrs.get("retry-after")
        if val:
            return max(1, min(30, int(float(val))))
    except (TypeError, ValueError):
        pass
    return default

STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")

app = FastAPI(title="Elinity Quizzes")

client = OpenAI(api_key=API_KEY, base_url=BASE_URL) if API_KEY else None


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message] = []
    # Optional personalization; in production wire these from the user's Profile.
    profile: dict | None = None


@app.get("/health")
def health():
    return {"ok": True, "model": MODEL, "configured": client is not None}


@app.post("/api/chat")
def chat(req: ChatRequest):
    if client is None:
        def err():
            yield _sse({"error": "No API key set. Add GROQ_API_KEY to the environment."})
        return StreamingResponse(err(), media_type="text/event-stream")

    # Keep the system prompt + the most recent turns (older context is summarized
    # implicitly by Lumi's running replies, so trimming rarely hurts continuity).
    recent = req.messages[-MAX_HISTORY_MESSAGES:]
    messages = [{"role": "system", "content": build_system_prompt(req.profile)}]
    messages += [{"role": m.role, "content": m.content} for m in recent]

    def generate():
        streamed_any = False
        # Retry on rate limits (Groq free tier caps tokens/minute). We only
        # retry while nothing has streamed yet, so the user never sees dupes.
        for attempt in range(MAX_RETRIES + 1):
            try:
                stream = client.chat.completions.create(
                    model=MODEL,
                    messages=messages,
                    temperature=0.8,
                    max_tokens=900,
                    stream=True,
                )
                for chunk in stream:
                    delta = chunk.choices[0].delta.content or ""
                    if delta:
                        streamed_any = True
                        yield _sse({"delta": delta})
                yield _sse({"done": True})
                return
            except RateLimitError as exc:
                if streamed_any or attempt == MAX_RETRIES:
                    yield _sse({"error": (
                        "Lumi hit the free-tier rate limit. Give it ~30 seconds "
                        "and try again — or upgrade the Groq plan for higher limits."
                    )})
                    return
                wait = _retry_after(exc, default=6 + attempt * 4)
                yield _sse({"info": f"Lumi is catching her breath… retrying in {wait}s"})
                time.sleep(wait)
            except Exception as exc:  # surface other provider errors to the UI
                yield _sse({"error": str(exc)})
                return

    return StreamingResponse(generate(), media_type="text/event-stream")


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
