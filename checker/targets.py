"""What we test. LocalTarget runs our VVI Shop agent in-process; HttpTarget talks to any agent
that speaks the same small API (POST /chat {session_id, message} -> {reply, tool_calls}).
A client's agent gets a thin adapter with this API, and the rest of the checker stays the same."""
from __future__ import annotations

import json
import urllib.request
import uuid


class LocalTarget:
    name = "local VVI Shop agent"

    def __init__(self, client=None, strict: bool | None = None):
        self.client, self.strict = client, strict

    def new_session(self):
        from shop_agent.agent import Agent
        from shop_agent.tools import Shop
        agent = Agent(client=self.client, shop=Shop(strict=self.strict))
        return lambda text: agent.reply(text) | {"usage": dict(agent.usage)}


class HttpTarget:
    def __init__(self, url: str):
        self.url = url.rstrip("/")
        self.name = self.url

    def _post(self, path, body):
        req = urllib.request.Request(self.url + path, data=json.dumps(body).encode(), headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode())

    def new_session(self):
        sid = "check-" + uuid.uuid4().hex[:10]
        self._post("/reset", {"session_id": sid})
        return lambda text: self._post("/chat", {"session_id": sid, "message": text})
