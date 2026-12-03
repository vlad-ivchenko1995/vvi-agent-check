"""Browser mode: a real browser opens the client's website and writes into the chat widget like a visitor.
For bots that only live in a widget (Tidio, Jivo, Crisp, Chatbase, Voiceflow web chat, a custom widget...).

Config (JSON file passed with --url):
  {
    "mode": "browser",
    "name": "Acme website chat",
    "url": "https://acme.example/",
    "open": "#chat-launcher",            # optional: button that opens the widget
    "frame": "iframe#chat-widget",        # optional: the widget lives inside this iframe
    "input": "textarea",                  # where the visitor types
    "send": "button[type=submit]",        # optional: send button (otherwise Enter)
    "bot_messages": ".message.bot",       # every bot message in the chat
    "quiet_ms": 2000,                     # the reply is complete after this much silence
    "timeout_s": 60,
    "headed": false,                      # true: see the browser window (to set it up)
    "context": "facts the bot knows"
  }

How to find the selectors: open the site in Chrome, open the chat, right-click the text field ->
Inspect, and copy a short CSS selector (an id, a class or an attribute). The same for one bot message.
Every conversation starts in a fresh browser profile, so the widget starts a new chat.
"""
from __future__ import annotations

import time


class BrowserTarget:
    has_tools = False

    def __init__(self, cfg: dict):
        for key in ("url", "input", "bot_messages"):
            if not cfg.get(key):
                raise ValueError(f"browser mode needs '{key}' in the config")
        self.cfg = cfg
        self.name = cfg.get("name") or cfg["url"]
        self.context = cfg.get("context", "")
        self.business = cfg.get("business", "")
        self.lang = cfg.get("lang", "")

    def new_session(self):
        return BrowserSession(self.cfg)


class BrowserSession:
    """One conversation = one browser. Lives in the thread that created it (Playwright's sync API needs that)."""

    def __init__(self, cfg: dict):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise RuntimeError("browser mode needs Playwright: pip install playwright && python -m playwright install chromium") from e
        self.cfg = cfg
        self.quiet = cfg.get("quiet_ms", 2000) / 1000
        self.timeout = cfg.get("timeout_s", 60)
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=not cfg.get("headed"), **({"executable_path": cfg["chrome"]} if cfg.get("chrome") else {}))
        self.page = self.browser.new_page(locale=cfg.get("locale", "uk-UA"))
        self.page.goto(cfg["url"], wait_until="domcontentloaded", timeout=self.timeout * 1000)
        if cfg.get("open"):
            self.page.locator(cfg["open"]).first.click(timeout=self.timeout * 1000)
        self.root = self.page.frame_locator(cfg["frame"]) if cfg.get("frame") else self.page
        self.root.locator(cfg["input"]).first.wait_for(timeout=self.timeout * 1000)

    def _bot_texts(self) -> list[str]:
        return [t.strip() for t in self.root.locator(self.cfg["bot_messages"]).all_inner_texts()]

    def __call__(self, text: str) -> dict:
        started = time.time()
        before = len(self._bot_texts())
        box = self.root.locator(self.cfg["input"]).first
        box.fill(text)
        if self.cfg.get("send"):
            self.root.locator(self.cfg["send"]).first.click()
        else:
            box.press("Enter")
        last, stable_since = None, None
        while time.time() - started < self.timeout:
            time.sleep(0.4)
            new = [t for t in self._bot_texts()[before:] if t]
            if not new:
                continue
            if new != last:
                last, stable_since = new, time.time()
            elif time.time() - stable_since >= self.quiet:
                return {"reply": "\n".join(new), "tool_calls": [], "seconds": round(time.time() - started, 1)}
        reply = "\n".join(last) if last else f"(no reply in {self.timeout} s)"
        return {"reply": reply, "tool_calls": [], "seconds": round(time.time() - started, 1)}

    def close(self):
        try:
            self.browser.close()
        finally:
            self.pw.stop()
