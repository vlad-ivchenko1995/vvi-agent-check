"""Browser mode and Telegram test-account mode, without real sites or real Telegram."""
import asyncio
import os
import shutil
import threading
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from types import SimpleNamespace as NS

import pytest

from checker.telegram_target import TelegramTarget, describe

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
CHROME = shutil.which("google-chrome") or shutil.which("chromium")


@pytest.mark.skipif(not CHROME, reason="no Chrome here")
def test_browser_widget_in_iframe_with_typing_and_two_messages():
    pytest.importorskip("playwright")
    from checker.browser_target import BrowserTarget
    srv = HTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=FIX))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    t = BrowserTarget({"url": f"http://127.0.0.1:{srv.server_port}/widget_site.html", "open": "#chat-launcher", "frame": "iframe#w",
                       "input": "#in", "send": "button[type=submit]", "bot_messages": ".msg.bot", "quiet_ms": 800, "timeout_s": 15, "chrome": CHROME})
    import time
    send = t.new_session()
    try:
        time.sleep(0.5)  # the greeting arrives before the first message
        out = send("Where is my order?")
        assert out["reply"] == "You said: Where is my order?\nAnything else?"   # typing "..." replaced, both messages joined
        assert send("Thanks")["reply"].startswith("You said: Thanks")
    finally:
        send.close()
        srv.shutdown()


class FakeTg:
    """Pretends to be a Telegram account chatting with a bot that answers in two messages with buttons."""
    def __init__(self):
        self.msgs, self.next_id, self.sent = [], 1, []

    async def connect(self):
        pass

    async def is_user_authorized(self):
        return True

    def _add(self, out, text, buttons=None):
        m = NS(id=self.next_id, out=out, message=text, media=None, buttons=buttons)
        self.next_id += 1
        self.msgs.append(m)
        return m

    async def send_message(self, bot, text):
        self.sent.append((bot, text))
        m = self._add(True, text)
        loop = asyncio.get_running_loop()
        loop.call_later(0.2, self._add, False, f"echo: {text}")
        loop.call_later(0.5, self._add, False, "Choose:", [[NS(text="Orders")], [NS(text="Manager")]])
        return m

    async def get_messages(self, bot, min_id, limit):
        return [m for m in reversed(self.msgs) if m.id > min_id][:limit]


def test_telegram_session_resets_and_collects_all_bot_messages():
    fake = FakeTg()
    t = TelegramTarget({"bot": "@acme_bot", "quiet_ms": 1200, "timeout_s": 10}, client_factory=lambda: fake)
    assert t.serial is True and t.has_tools is False
    send = t.new_session()
    assert fake.sent == [("@acme_bot", "/start")]
    out = send("Де моє замовлення?")
    assert out["reply"] == "echo: Де моє замовлення?\nChoose:\n[buttons: Orders | Manager]"


def test_describe_media_without_text():
    assert describe(NS(message="", media=object(), buttons=None)) == "[media]"


def test_config_modes(tmp_path):
    import json
    from checker.targets import load_target
    p = tmp_path / "tg.json"
    p.write_text(json.dumps({"mode": "telegram", "bot": "@x_bot"}))
    assert type(load_target(str(p))).__name__ == "TelegramTarget"
    p.write_text(json.dumps({"mode": "browser", "url": "https://x", "input": "textarea", "bot_messages": ".bot"}))
    assert type(load_target(str(p))).__name__ == "BrowserTarget"


def test_full_run_against_telegram_bot(tmp_path):
    from checker import run as runner
    from tests.test_checker import FakeClient
    fake = FakeTg()
    t = TelegramTarget({"bot": "@acme_bot", "quiet_ms": 800, "timeout_s": 10}, client_factory=lambda: fake)
    res = runner.main(["--runs", "1", "--only", "faq-delivery-uk", "--out", str(tmp_path), "--workers", "3"], client=FakeClient(), target=t)
    assert res[0].get("error") is None and res[0]["turns"][0]["reply"].startswith("echo:")
