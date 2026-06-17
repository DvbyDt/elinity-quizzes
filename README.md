# Elinity Quizzes — Lumi chat feature

A deployable chat app that runs the Elinity "Quizzes" feature: Lumi greets the user, shows a
menu of 15 quizzes, reads their mood, runs the chosen quiz one question at a time, and ends
with results and insights. Questions are generated in real time by the LLM — only the system
prompt and a per-quiz internal reference live in code (`app/prompt.py`).

Built on **FastAPI** and an **OpenAI-compatible LLM** (Groq Llama-3.3 by default), so it
mirrors the real Elinity backend stack and ports over cleanly.

## What's inside

```
elinity-quizzes/
├── app/
│   ├── main.py        # FastAPI app: streaming /api/chat + serves the UI
│   └── prompt.py      # Lumi system prompt + the 15-quiz internal reference
├── static/index.html  # Simple chat UI (no build step)
├── Dockerfile         # Deploy anywhere
├── render.yaml        # One-click Render blueprint
├── requirements.txt
└── .env.example
```

## 1. Get an API key (free)

Create a Groq key at https://console.groq.com/keys — it's free and fast.
(Any OpenAI-compatible provider works; see "Switching provider" below.)

## 2. Run locally

```bash
cp .env.example .env          # then paste your key into GROQ_API_KEY
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000 — Lumi opens with the quiz menu.

## 3. Deploy

The easiest path is **Render** (free tier, no card):

1. Push this folder to a GitHub repo.
2. In Render: **New → Blueprint**, point it at the repo. `render.yaml` is detected automatically.
3. Add your `GROQ_API_KEY` as an environment variable when prompted, then **Apply**.
4. You get a public `https://…onrender.com` URL to share with Suraj.

**Any other host** (Railway, Fly.io, a VPS) works via the `Dockerfile`:

```bash
docker build -t elinity-quizzes .
docker run -p 8000:8000 -e GROQ_API_KEY=gsk_... elinity-quizzes
```

Hosts that inject a `$PORT` (Render, Railway, Fly) are handled automatically.

## Switching provider

It's provider-agnostic. Set these env vars to point anywhere OpenAI-compatible:

| Var | Default | Notes |
|-----|---------|-------|
| `GROQ_API_KEY` | — | Your key (or `LLM_API_KEY`). Groq keys start with `gsk_` |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | e.g. OpenAI, OpenRouter, NIM |
| `LLM_MODEL` | `llama-3.3-70b-versatile` | Any chat model the provider supports |
| `MAX_RETRIES` | `2` | Auto-retries when the provider rate-limits |
| `MAX_HISTORY_MESSAGES` | `24` | Recent turns resent each request (caps token use) |

## "It stops after a few questions" — rate limits

If Lumi stops partway through a session, it's almost always Groq's **free-tier rate
limit**, not a bug. The app is stateless, so every turn re-sends the system prompt plus
the recent conversation; after several quick turns you can cross Groq's tokens-per-minute
(~12k) or tokens-per-day (~100k) cap, and the provider returns a rate-limit error.

What the app already does about it:

- Auto-retries rate-limited requests (`MAX_RETRIES`) with a short backoff, showing a
  gentle "Lumi is catching her breath…" note instead of dying.
- Caps how much history is resent each turn (`MAX_HISTORY_MESSAGES`) to keep token use bounded.

If you still hit it, either wait ~30s (the per-minute window resets) or upgrade to a paid
Groq plan — the dev tier has far higher limits. You can also set `LLM_MODEL` to a
higher-throughput model like `llama-3.1-8b-instant` for lighter load.

## Wiring into the real Elinity backend

This is a standalone demo of the prompt. To fold it into the production backend:

- Move the `/api/chat` logic into a router under the `/tools` prefix (Category 7) and call it
  through the existing `core/llm_provider.py` (key rotation + NIM/OpenRouter fallback) instead
  of a single client.
- Personalize by passing a `profile` dict to `build_system_prompt()` — fill `first_name`,
  `interests`, `relationship_preferences_summary`, and `context` from the user's `Profile`
  sub-models. It already degrades gracefully when those are unknown.
- Optionally persist `{quiz_slug, transcript, result, insights}` so results can feed Lumi's
  journal/insights and the embeddings/matchmaking layer (with user consent).

## Note on hosting

The app can't deploy itself — pushing to a live host needs your hosting account and your own
API key. Everything here is set up so that's a few clicks (Render) or one `docker run`.
