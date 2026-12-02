"""One Anthropic client for the shopper and the judge, with token counting."""
from __future__ import annotations

import os

SHOPPER_MODEL = os.getenv("SHOPPER_MODEL", "claude-haiku-5-5")
JUDGE_MODEL = os.getenv("JUDGE_MODEL", "claude-sonnet-5-5")


class Usage:
    def __init__(self):
        self.by_role: dict[str, dict] = {}

    def add(self, role: str, resp):
        u = getattr(resp, "usage", None)
        d = self.by_role.setdefault(role, {"input_tokens": 0, "output_tokens": 0})
        if u:
            d["input_tokens"] += getattr(u, "input_tokens", 0) or 0
            d["output_tokens"] += getattr(u, "output_tokens", 0) or 0


def make_client():
    import anthropic
    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        raise SystemExit("No ANTHROPIC_API_KEY: put it in .env (see README, step 7)")
    return anthropic.Anthropic()
