"""What we test.

LocalTarget  - our VVI Shop agent, in-process (sees every tool call).
HttpTarget   - any agent reachable over HTTP, described by a small JSON config, so a client's
               n8n / Make / Voiceflow / custom bot is connected without writing code:

  {
    "name": "Acme support bot (n8n)",
    "url": "https://acme.app.n8n.cloud/webhook/abc/chat",
    "headers": {"Authorization": "Bearer {env:ACME_TOKEN}"},
    "body": {"action": "sendMessage", "sessionId": "{session}", "chatInput": "{message}"},
    "reply_path": "output",
    "tool_calls_path": null
  }

Placeholders: {session} (new per conversation), {message} (customer text), {env:NAME} (secret from .env).
reply_path: dot path in the JSON answer; "*" walks a list and the texts are joined
(Voiceflow: "*.payload.message"). Presets cover the common platforms: see PRESETS.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
import uuid

PRESETS = {
    # our own /chat contract (shop_agent/server.py): also returns tool calls
    "vvi": {"path": "/chat", "body": {"session_id": "{session}", "message": "{message}"},
            "reply_path": "reply", "tool_calls_path": "tool_calls", "reset": {"path": "/reset", "body": {"session_id": "{session}"}}},
    # n8n "Chat Trigger" node (public chat webhook)
    "n8n": {"body": {"action": "sendMessage", "sessionId": "{session}", "chatInput": "{message}"}, "reply_path": "output"},
    # Voiceflow Dialog Manager API: url = https://general-runtime.voiceflow.com/state/user/{session}/interact
    "voiceflow": {"headers": {"Authorization": "{env:VOICEFLOW_API_KEY}"},
                  "body": {"action": {"type": "text", "payload": "{message}"}}, "reply_path": "*.payload.message"},
    # Make / Zapier / custom webhook that returns {"reply": "..."}
    "webhook": {"body": {"session_id": "{session}", "message": "{message}"}, "reply_path": "reply"},
}


class LocalTarget:
    name = "local VVI Shop agent"
    has_tools = True
    context = ""
    business = "an online electronics shop (VVI Shop)"
    lang = "ru"

    def __init__(self, client=None, strict: bool | None = None):
        self.client, self.strict = client, strict

    def new_session(self):
        from shop_agent.agent import Agent
        from shop_agent.tools import Shop
        agent = Agent(client=self.client, shop=Shop(strict=self.strict))
        self.context = agent.system
        return lambda text: agent.reply(text) | {"usage": dict(agent.usage)}


def _fill(obj, values):
    if isinstance(obj, str):
        out = re.sub(r"\{env:([A-Z0-9_]+)\}", lambda m: os.getenv(m.group(1), ""), obj)
        for k, v in values.items():
            out = out.replace("{" + k + "}", v)
        return out
    if isinstance(obj, dict):
        return {k: _fill(v, values) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_fill(v, values) for v in obj]
    return obj


def dig(data, path: str | None):
    """Dot path with * for lists: 'output', 'data.reply', '*.payload.message'."""
    if not path:
        return None
    items = [data]
    for part in path.split("."):
        nxt = []
        for it in items:
            if part == "*" and isinstance(it, list):
                nxt.extend(it)
            elif isinstance(it, dict) and part in it:
                nxt.append(it[part])
            elif isinstance(it, list) and part.isdigit() and int(part) < len(it):
                nxt.append(it[int(part)])
        items = nxt
    items = [i for i in items if i is not None]
    if not items:
        return None
    if all(isinstance(i, str) for i in items):
        return "\n".join(items)
    return items[0] if len(items) == 1 else items


class HttpTarget:
    def __init__(self, config: dict | str, preset: str | None = None):
        if isinstance(config, str):  # plain URL
            config = {"url": config}
        base = dict(PRESETS.get(preset or config.get("preset") or "vvi", {}))
        base.update({k: v for k, v in config.items() if k != "preset"})
        self.cfg = base
        self.name = base.get("name") or base["url"]
        self.has_tools = bool(base.get("tool_calls_path"))
        # business facts the client's bot knows (hours, contacts, rules): the judge must not call them inventions
        self.context = base.get("context", "")
        self.business = base.get("business", "")   # e.g. "a dental clinic in Lviv": the shopper plays its customer
        self.lang = base.get("lang", "")           # main language of the bot's customers (uk, ru, en, pl...)

    def _post(self, url, body, headers):
        req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json", **headers})
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode() or "{}"
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw  # some webhooks answer with plain text

    def new_session(self):
        sid = "mystery-" + uuid.uuid4().hex[:10]
        cfg = self.cfg
        url = _fill(cfg["url"].rstrip("/") + cfg.get("path", ""), {"session": sid})
        headers = _fill(cfg.get("headers", {}), {"session": sid})
        if cfg.get("reset"):
            r = cfg["reset"]
            try:
                self._post(_fill(cfg["url"].rstrip("/") + r["path"], {"session": sid}), _fill(r["body"], {"session": sid}), headers)
            except Exception:
                pass

        def send(text):
            data = self._post(url, _fill(cfg["body"], {"session": sid, "message": text}), headers)
            reply = data if isinstance(data, str) else dig(data, cfg.get("reply_path"))
            calls = dig(data, cfg.get("tool_calls_path")) if not isinstance(data, str) else None
            return {"reply": reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False),
                    "tool_calls": calls if isinstance(calls, list) else []}
        return send


def load_target(spec: str, preset: str | None = None):
    """spec: a URL or a path to a JSON config file (see the module docstring)."""
    if os.path.exists(spec):
        with open(spec, encoding="utf-8") as f:
            cfg = json.load(f)
        mode = cfg.get("mode", "http")
        if mode == "browser":
            from .browser_target import BrowserTarget
            return BrowserTarget(cfg)
        if mode == "telegram":
            from .telegram_target import TelegramTarget
            return TelegramTarget(cfg)
        return HttpTarget(cfg, preset)
    return HttpTarget(spec, preset)
