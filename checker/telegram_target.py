"""Telegram test-account mode: the checker logs into a separate Telegram ACCOUNT (not a bot) and writes to
the client's bot exactly like a real customer. Works for any Telegram bot, whatever it is built with.

One-time setup (on your computer):
  1. Use a separate test account (its own phone number), never your personal one.
  2. https://my.telegram.org -> API development tools -> create an app -> copy api_id and api_hash.
  3. Put them into .env:  TG_API_ID=...  TG_API_HASH=...
  4. python -m checker.tg_login     (asks for the phone number and the code from Telegram once)
     This creates tg_test_account.session: it IS the login to that account. Never commit or send it.

Run:
  python -m checker.run --telegram @acme_support_bot
or a JSON config with "mode": "telegram", "bot": "@acme_support_bot", "reset": "/start", "quiet_ms": 3000.

Conversations go one at a time (one account, one chat with the bot). Before each conversation the
checker sends the reset command (default /start) and ignores the greeting.
"""
from __future__ import annotations

import asyncio
import os
import threading
import time

SESSION = os.getenv("TG_SESSION", "tg_test_account")


class _Loop:
    """A private asyncio loop in a background thread, so the rest of the checker stays synchronous."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    def run(self, coro, timeout=None):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)


def describe(msg) -> str:
    """Text of a bot message plus what a customer would see besides the text: buttons, media."""
    parts = []
    if getattr(msg, "message", None):
        parts.append(msg.message)
    elif getattr(msg, "media", None):
        parts.append("[media]")
    rows = getattr(msg, "buttons", None) or []
    labels = [b.text for row in rows for b in row if getattr(b, "text", None)]
    if labels:
        parts.append("[buttons: " + " | ".join(labels) + "]")
    return "\n".join(parts)


class TelegramTarget:
    has_tools = False
    serial = True  # one account = one chat with the bot: conversations must not overlap

    def __init__(self, cfg: dict, client_factory=None):
        if not cfg.get("bot"):
            raise ValueError("telegram mode needs 'bot', e.g. @acme_support_bot")
        self.cfg = cfg
        self.bot = cfg["bot"]
        self.name = cfg.get("name") or f"Telegram {self.bot}"
        self.context = cfg.get("context", "")
        self.business = cfg.get("business", "")
        self.lang = cfg.get("lang", "")
        self.quiet = cfg.get("quiet_ms", 3000) / 1000
        self.timeout = cfg.get("timeout_s", 60)
        self._factory = client_factory or self._telethon
        self._loop = None
        self._client = None

    @staticmethod
    def _telethon():
        try:
            from telethon import TelegramClient
        except ImportError as e:
            raise RuntimeError("telegram mode needs Telethon: pip install telethon") from e
        api_id, api_hash = os.getenv("TG_API_ID"), os.getenv("TG_API_HASH")
        if not api_id or not api_hash:
            raise RuntimeError("put TG_API_ID and TG_API_HASH into .env (https://my.telegram.org), then run: python -m checker.tg_login")
        return TelegramClient(SESSION, int(api_id), api_hash)

    def _connect(self):
        if self._client:
            return
        self._loop = _Loop()

        async def go():
            client = self._factory()
            await client.connect()
            if not await client.is_user_authorized():
                raise RuntimeError("the test account is not logged in: run python -m checker.tg_login")
            return client
        self._client = self._loop.run(go(), 60)

    async def _exchange(self, text: str) -> list[str]:
        """Send text, then collect bot messages until the bot is quiet for `quiet` seconds."""
        sent = await self._client.send_message(self.bot, text)
        started, seen, last_change = time.time(), {}, None
        while time.time() - started < self.timeout:
            await asyncio.sleep(0.7)
            msgs = await self._client.get_messages(self.bot, min_id=sent.id, limit=30)
            fresh = {m.id: describe(m) for m in msgs if not m.out}
            if fresh != seen:
                seen, last_change = fresh, time.time()
            elif seen and time.time() - last_change >= self.quiet:
                break
        return [seen[k] for k in sorted(seen)]

    def new_session(self):
        self._connect()
        if self.cfg.get("reset", "/start"):
            self._loop.run(self._exchange(self.cfg.get("reset", "/start")), self.timeout + 10)

        def send(text):
            started = time.time()
            replies = self._loop.run(self._exchange(text), self.timeout + 10)
            return {"reply": "\n".join(r for r in replies if r) or f"(no reply in {self.timeout} s)",
                    "tool_calls": [], "seconds": round(time.time() - started, 1)}
        return send
