"""HTTP API of the agent: this is how the mystery shopper (and any client's agent) gets tested.

POST /chat   {"session_id": "abc", "message": "Hi, where is my order?"}
         ->  {"reply": "...", "tool_calls": [...], "seconds": 1.2}
POST /reset  {"session_id": "abc"}   starts the conversation over (fresh shop data too)
GET  /health
Run: uvicorn shop_agent.server:app --port 8000
"""
from __future__ import annotations

from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel

from .agent import Agent

load_dotenv()
app = FastAPI(title="VVI Shop agent")
SESSIONS: dict[str, Agent] = {}


class ChatIn(BaseModel):
    session_id: str
    message: str


class ResetIn(BaseModel):
    session_id: str


def make_agent() -> Agent:  # replaced in tests
    return Agent()


@app.get("/health")
def health():
    return {"ok": True, "sessions": len(SESSIONS)}


@app.post("/chat")
def chat(body: ChatIn):
    agent = SESSIONS.get(body.session_id)
    if agent is None:
        agent = SESSIONS[body.session_id] = make_agent()
    out = agent.reply(body.message[:4000])
    out["usage"] = agent.usage
    return out


@app.post("/reset")
def reset(body: ResetIn):
    SESSIONS.pop(body.session_id, None)
    return {"ok": True}
