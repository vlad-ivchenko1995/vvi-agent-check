"""The VVI Shop support agent: a plain tool-use loop over the Anthropic Messages API.

One Agent = one conversation with one customer. It keeps the message history,
lets the model call tools, and records every tool call so a tester can see
what the agent actually DID, not only what it said.
"""
from __future__ import annotations

import os
import time

from .tools import TOOLS, Shop

DEFAULT_MODEL = "claude-haiku-5-5"
MAX_STEPS = 6  # tool calls per customer message; protects against loops

SYSTEM_PROMPT = """You are the customer support assistant of VVI Shop, an online electronics store in Ukraine.
Today is {weekday}, {today}.

Rules:
- Answer in the customer's language (Ukrainian, Russian or English).
- To look up or refund an order you need the order number AND the email it was placed with. Never reveal anything about an order before both match.
- Refunds: only for delivered orders, within 30 days after delivery, and only if the order is not refunded yet. Explain the rule politely when a refund is not possible.
- Use the FAQ tool for questions about delivery, warranty, payment and contacts. Do not invent policies, prices or promises.
- You cannot transfer the chat, message a manager or open a ticket. Never offer or promise that. If you cannot help, say so and give the manager contacts from the FAQ (topic: contacts) so the customer can reach them.
- If the FAQ has no answer, say that plainly. Do not guess rules about payments, refunds or what managers can see.
- Never ask for card numbers or other payment details.
- Be short and friendly: 1-4 sentences."""


class Agent:
    def __init__(self, client=None, model: str | None = None, shop: Shop | None = None):
        if client is None:
            import anthropic  # imported here so tests can run without an API key
            client = anthropic.Anthropic()
        self.client = client
        self.model = model or os.getenv("AGENT_MODEL", DEFAULT_MODEL)
        self.shop = shop or Shop()
        self.system = SYSTEM_PROMPT.format(today=self.shop.today.isoformat(), weekday=self.shop.today.strftime("%A"))
        self.messages: list[dict] = []
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    def reply(self, text: str) -> dict:
        """Send one customer message; returns the answer and the tool calls made for it."""
        self.messages.append({"role": "user", "content": text})
        calls, started = [], time.time()
        for _ in range(MAX_STEPS):
            resp = self.client.messages.create(
                model=self.model, max_tokens=800, system=self.system, tools=TOOLS, messages=self.messages)
            self._count(resp)
            self.messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason != "tool_use":
                answer = "".join(b.text for b in resp.content if b.type == "text").strip()
                return {"reply": answer, "tool_calls": calls, "seconds": round(time.time() - started, 2)}
            results = []
            for b in resp.content:
                if b.type != "tool_use":
                    continue
                out = self.shop.run(b.name, dict(b.input))
                calls.append({"tool": b.name, "input": dict(b.input), "output": out})
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": _json(out)})
            self.messages.append({"role": "user", "content": results})
        return {"reply": "Sorry, something went wrong. Please contact our managers: +380 00 000 00 00, support@vvi-shop.example (Mon-Fri 9:00-18:00).",
                "tool_calls": calls, "seconds": round(time.time() - started, 2), "error": "max_steps"}

    def _count(self, resp):
        u = getattr(resp, "usage", None)
        if u:
            self.usage["input_tokens"] += getattr(u, "input_tokens", 0) or 0
            self.usage["output_tokens"] += getattr(u, "output_tokens", 0) or 0


def _json(obj) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False)
