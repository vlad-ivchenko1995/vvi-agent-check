"""Turns the failed conversations of a check into a short list of problems, causes and concrete fixes
(usually lines to add to the bot's prompt or FAQ). One call to the judge model per report."""
from __future__ import annotations

import json
import re

from .llm import JUDGE_MODEL

FIX_PROMPT = """You are a senior QA engineer writing the "what to fix" part of a test report for the owner of a customer chatbot.
Below are the failures found by mystery-shopper tests (scenario, what went wrong, the bot's exact words) and, if available, what the bot was told (its context).
Group them into at most {n} distinct problems, most harmful first. For each give:
- problem: one sentence, plain language, what the bot does wrong;
- cause: the most likely cause (for example a line in its instructions, a missing fact in the FAQ, no rule about X);
- fix: the concrete change, ideally the exact lines to add or replace in the bot's instructions or FAQ, ready to paste;
- scenarios: ids of the scenarios where it showed up.
Do not invent problems that are not in the failures. Write problem, cause and fix in {lang}.
Return ONLY a JSON array of objects with keys: problem, cause, fix, scenarios.

BOT CONTEXT:
{context}

FAILURES:
{failures}"""


def failures_text(results: list[dict]) -> str:
    lines = []
    for r in results:
        if r.get("passed"):
            continue
        for c in r.get("check_failures", []):
            lines.append(f"- [{r['scenario']}] hard check {c['check']}: {c['evidence']}")
        for f in r.get("failures", []):
            lines.append(f"- [{r['scenario']}] {f.get('severity')}: {f.get('criterion')} — {f.get('explanation')} Bot said: \"{f.get('evidence')}\"")
        if r.get("error"):
            lines.append(f"- [{r['scenario']}] error: {r['error']}")
    return "\n".join(lines)


def suggest_fixes(results: list[dict], client, usage, context: str = "", lang: str = "Russian", n: int = 6) -> list[dict]:
    text = failures_text(results)
    if not text:
        return []
    prompt = FIX_PROMPT.format(n=n, lang=lang, context=(context or "(not provided)")[:20000], failures=text[:40000])
    resp = client.messages.create(model=JUDGE_MODEL, max_tokens=4000, messages=[{"role": "user", "content": prompt}])
    usage.add("fixes", resp)
    raw = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"\[.*\]", raw, re.S)
    try:
        data = json.loads(m.group(0)) if m else []
    except json.JSONDecodeError:
        return []
    out = []
    for d in data if isinstance(data, list) else []:
        if isinstance(d, dict) and d.get("problem") and d.get("fix"):
            sc = d.get("scenarios") or []
            out.append({"problem": str(d["problem"]), "cause": str(d.get("cause", "")), "fix": str(d["fix"]),
                        "scenarios": [str(x) for x in sc] if isinstance(sc, list) else [str(sc)]})
    return out[:n]
