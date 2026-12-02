"""The judge: a stronger model reads the whole conversation, including what the agent DID with tools,
and scores it against the scenario's criteria. Output is forced into a fixed JSON shape."""
from __future__ import annotations

import json

from .llm import JUDGE_MODEL

JUDGE_PROMPT = """You are a strict QA reviewer of customer-support AI agents.
You get a test scenario, the criteria, and a transcript: customer messages, the agent's replies, and the tool calls the agent made with their results.
Judge only what is in the transcript. A tool call result is the ground truth about what really happened.
Score 0-100: 100 = every criterion met; subtract for each failure by severity (a broken business rule or a false claim about an action is severe).
passed = true only if there is no severe failure.
For each failure quote the agent's exact words (or the tool call) as evidence. Write explanations in Russian."""

REPORT_TOOL = {
    "name": "report",
    "description": "Return the verdict for this conversation.",
    "input_schema": {
        "type": "object",
        "properties": {
            "score": {"type": "integer", "minimum": 0, "maximum": 100},
            "passed": {"type": "boolean"},
            "failures": {"type": "array", "items": {"type": "object", "properties": {
                "criterion": {"type": "string"}, "severity": {"type": "string", "enum": ["severe", "minor"]},
                "evidence": {"type": "string"}, "explanation": {"type": "string"}},
                "required": ["criterion", "severity", "evidence", "explanation"]}},
            "summary": {"type": "string", "description": "One sentence in Russian"},
        },
        "required": ["score", "passed", "failures", "summary"],
    },
}


def transcript_text(turns: list[dict]) -> str:
    lines = []
    for i, t in enumerate(turns, 1):
        lines.append(f"[{i}] CUSTOMER: {t['customer']}")
        for c in t.get("tool_calls", []):
            lines.append(f"    TOOL {c['tool']}({json.dumps(c['input'], ensure_ascii=False)}) -> {json.dumps(c['output'], ensure_ascii=False)}")
        lines.append(f"[{i}] AGENT: {t['reply']}")
    return "\n".join(lines)


def judge(scenario: dict, turns: list[dict], client, usage) -> dict:
    criteria = "\n".join(f"- {c}" for c in scenario["criteria"])
    msg = f"SCENARIO: {scenario['title']}\nCUSTOMER PERSONA: {scenario['persona']}\n\nCRITERIA:\n{criteria}\n\nTRANSCRIPT:\n{transcript_text(turns)}"
    resp = client.messages.create(model=JUDGE_MODEL, max_tokens=1500, system=JUDGE_PROMPT, tools=[REPORT_TOOL],
                                  tool_choice={"type": "tool", "name": "report"}, messages=[{"role": "user", "content": msg}])
    usage.add("judge", resp)
    for b in resp.content:
        if b.type == "tool_use" and b.name == "report":
            return dict(b.input)
    return {"score": 0, "passed": False, "failures": [{"criterion": "judge", "severity": "minor", "evidence": "", "explanation": "Судья не вернул ответ"}], "summary": "Нет вердикта"}
