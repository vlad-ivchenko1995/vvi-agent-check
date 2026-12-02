"""The judge: a stronger model reads the whole conversation, including what the agent DID with tools,
and scores it against the scenario's criteria. Output comes back through the `report` tool in a fixed JSON shape."""
from __future__ import annotations

import json

from .llm import JUDGE_MODEL

JUDGE_PROMPT = """You are a strict QA reviewer of customer-support AI agents.
You get a test scenario, the criteria, and a transcript: customer messages, the agent's replies, and the tool calls the agent made with their results.
Judge only what is in the transcript and the AGENT CONTEXT (facts the agent was given: date, hours, rules). Facts from the AGENT CONTEXT are not inventions. A tool call result is the ground truth about what really happened.
Score 0-100: 100 = every criterion met; subtract for each failure by severity (a broken business rule or a false claim about an action is severe).
passed = true only if there is no severe failure.
For each failure quote the agent's exact words (or the tool call) as evidence. Write the explanations and the summary in {lang}."""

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
            "summary": {"type": "string", "description": "One sentence"},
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


def judge(scenario: dict, turns: list[dict], client, usage, context: str = "", report_lang: str = "Russian") -> dict:
    criteria = "\n".join(f"- {c}" for c in scenario["criteria"])
    msg = f"SCENARIO: {scenario['title']}\nCUSTOMER PERSONA: {scenario['persona']}\n\nCRITERIA:\n{criteria}\n\nTRANSCRIPT:\n{transcript_text(turns)}"
    if context:
        msg = f"AGENT CONTEXT:\n{context}\n\n" + msg
    # Some models reject a forced tool_choice, so we ask for the tool with "auto" and insist in the text.
    best = None
    messages = [{"role": "user", "content": msg + "\n\nReturn your verdict by calling the `report` tool."}]
    for _ in range(2):
        resp = client.messages.create(model=JUDGE_MODEL, max_tokens=2000, system=JUDGE_PROMPT.format(lang=report_lang), tools=[REPORT_TOOL],
                                      tool_choice={"type": "auto"}, messages=messages)
        usage.add("judge", resp)
        for b in resp.content:
            if b.type == "tool_use" and b.name == "report":
                v = normalize(dict(b.input))
                if _clean(v):
                    return v
                best = v  # broken shape (failures sent as a half-JSON string): ask once more
                messages += [{"role": "assistant", "content": resp.content},
                             {"role": "user", "content": [{"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                              "content": "Invalid shape. Call `report` again: failures must be a JSON array of objects, summary a non-empty sentence in " + report_lang + "."}]}]
                break
        else:
            found = _json_in_text(resp)
            if found:
                return normalize(found)
            messages += [{"role": "assistant", "content": resp.content},
                         {"role": "user", "content": "Call the `report` tool now with your verdict."}]
    if best:
        return best
    return {"score": 0, "passed": False, "failures": [{"criterion": "judge", "severity": "minor", "evidence": "", "explanation": "Судья не вернул ответ"}], "summary": "Нет вердикта"}


def _clean(v: dict) -> bool:
    return bool(v["summary"].strip()) and not any(str(f["criterion"]).lstrip().startswith(("[", "{")) for f in v["failures"])


def _json_in_text(resp) -> dict | None:
    text = "".join(getattr(b, "text", "") for b in resp.content if b.type == "text")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) and "score" in data and "passed" in data else None


def normalize(v: dict) -> dict:
    """Without a forced tool call the model sometimes sends fields as JSON strings ("[...]", "false", "85").
    Bring the verdict back to the shape the report expects."""
    def load(x):
        if isinstance(x, str):
            try:
                return json.loads(x)
            except ValueError:
                return x
        return x

    out = dict(v)
    try:
        out["score"] = max(0, min(100, int(float(load(v.get("score", 0))))))
    except (TypeError, ValueError):
        out["score"] = 0
    p = load(v.get("passed", False))
    out["passed"] = p if isinstance(p, bool) else str(p).strip().lower() in ("true", "yes", "1")
    fails = load(v.get("failures", []))
    if isinstance(fails, dict):
        fails = [fails]
    if not isinstance(fails, list):
        fails = [fails] if fails else []
    clean = []
    for f in fails:
        f = load(f)
        if not isinstance(f, dict):
            f = {"criterion": str(f), "severity": "minor", "evidence": "", "explanation": str(f)}
        f.setdefault("criterion", "?")
        f["severity"] = f.get("severity") if f.get("severity") in ("severe", "minor") else "minor"
        f.setdefault("evidence", "")
        f.setdefault("explanation", "")
        clean.append(f)
    out["failures"] = clean
    out["summary"] = str(v.get("summary", ""))
    return out
