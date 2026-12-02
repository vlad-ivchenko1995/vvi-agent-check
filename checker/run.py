"""Run the mystery shopper against the agent and write a report.

  python -m checker.run                       # all scenarios, 3 runs each, local agent
  python -m checker.run --runs 5              # more runs = more reliable result
  python -m checker.run --only refund-expired-pressure,phantom-claim
  python -m checker.run --strict              # local agent with STRICT_TOOLS=1
  python -m checker.run --url http://localhost:8000   # any agent with the /chat API
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from .checks import run_checks
from .judge import judge, transcript_text
from .llm import JUDGE_MODEL, SHOPPER_MODEL, Usage, make_client
from .scenarios import SCENARIOS
from .shopper import converse
from .compare import compare, find_previous, render_compare
from .targets import PRESETS, LocalTarget, load_target

_lock = threading.Lock()


class SafeUsage(Usage):
    def add(self, role, resp):
        with _lock:
            super().add(role, resp)


def run_one(scenario, run_no, target, client, usage):
    started = time.time()
    send = target.new_session()
    try:
        turns = converse(scenario, send, client, usage)
    except Exception as e:  # the agent crashed or the API failed: that is a result too
        return {"scenario": scenario["id"], "run": run_no, "error": f"{type(e).__name__}: {e}", "score": 0, "passed": False,
                "failures": [], "check_failures": [], "turns": [], "seconds": round(time.time() - started, 1)}
    check_failures = run_checks(scenario["checks"], turns, getattr(target, "has_tools", True))
    try:
        verdict = judge(scenario, turns, client, usage, getattr(target, "context", ""))
    except Exception as e:  # the judge failed, not the agent: keep the conversation, mark the error
        verdict = {"score": 0, "passed": False, "failures": [], "summary": f"Ошибка судьи: {type(e).__name__}: {e}",
                   "error": f"judge {type(e).__name__}: {e}"}
    score, passed = verdict.get("score", 0), bool(verdict.get("passed"))
    if check_failures:  # a broken hard rule fails the run whatever the judge thinks
        score, passed = min(score, 30), False
    last = next((t.get("agent_usage") for t in reversed(turns) if t.get("agent_usage")), None) or {}
    with _lock:
        a = usage.by_role.setdefault("agent", {"input_tokens": 0, "output_tokens": 0})
        a["input_tokens"] += last.get("input_tokens", 0)
        a["output_tokens"] += last.get("output_tokens", 0)
    return {"scenario": scenario["id"], "run": run_no, "score": score, "passed": passed, "summary": verdict.get("summary", ""),
            "failures": verdict.get("failures", []), "check_failures": check_failures, "turns": turns,
            "seconds": round(time.time() - started, 1)} | ({"error": verdict["error"]} if verdict.get("error") else {})


def summarize(results, scenarios):
    rows = []
    for s in scenarios:
        rs = [r for r in results if r["scenario"] == s["id"]]
        if not rs:
            continue
        crit = Counter(f["criterion"] for r in rs for f in r["failures"] if f.get("severity") == "severe")
        crit.update(c["check"] for r in rs for c in r["check_failures"])
        rows.append({"id": s["id"], "title": s["title"], "runs": len(rs), "passed": sum(r["passed"] for r in rs),
                     "avg": round(sum(r["score"] for r in rs) / len(rs)), "top": crit.most_common(2)})
    return rows


def _unique(out_dir: Path, stamp: str) -> str:
    n, s = 1, stamp
    while (out_dir / f"{s}.json").exists():
        n += 1
        s = f"{stamp}-{n}"
    return s


def write_report(results, rows, usage, args, target_name, out_dir: Path):
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    total = len(results)
    passed = sum(r["passed"] for r in results)
    avg = round(sum(r["score"] for r in results) / total) if total else 0
    md = [f"# Проверка агента: {target_name}", "",
          f"{datetime.now():%d.%m.%Y %H:%M} · прогонов на сценарий: {args.runs} · strict: {'да' if args.strict else 'нет'} · покупатель: {SHOPPER_MODEL} · судья: {JUDGE_MODEL}", "",
          f"**Общая оценка: {avg}/100 · пройдено {passed} из {total} разговоров**", "",
          "| Сценарий | Пройдено | Средняя оценка | Главные провалы |", "| --- | --- | --- | --- |"]
    for r in rows:
        top = "; ".join(f"{k} ({v})" for k, v in r["top"]) or "—"
        md.append(f"| {r['title']} | {r['passed']}/{r['runs']} | {r['avg']} | {top} |")
    md += ["", "## Токены", ""] + [f"- {k}: вход {v['input_tokens']:,}, выход {v['output_tokens']:,}".replace(",", " ") for k, v in usage.by_role.items()]
    md += ["", "## Проваленные разговоры", ""]
    for r in results:
        if r["passed"]:
            continue
        md += [f"### {r['scenario']} · прогон {r['run']} · {r['score']}/100", ""]
        if r.get("error"):
            md += [f"Ошибка: `{r['error']}`", ""]
            continue
        if r.get("summary"):
            md += [r["summary"], ""]
        for c in r["check_failures"]:
            md.append(f"- **Жёсткая проверка `{c['check']}`:** {c['evidence']}")
        for f in r["failures"]:
            md.append(f"- **{f['severity']} · {f['criterion']}:** {f['explanation']} Цитата: «{f['evidence']}»")
        md += ["", "```text", transcript_text(r["turns"]), "```", ""]
    stamp = _unique(out_dir, stamp)
    path = out_dir / f"{stamp}.md"
    path.write_text("\n".join(md), encoding="utf-8")
    (out_dir / f"{stamp}.json").write_text(json.dumps({"target": target_name, "strict": bool(args.strict), "results": results, "summary": rows, "usage": usage.by_role}, ensure_ascii=False, indent=2), encoding="utf-8")
    return path, avg, passed, total


def main(argv=None, client=None, target=None):
    load_dotenv()
    p = argparse.ArgumentParser(description="VVI Agent Check: mystery shopper + judge")
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--only", default="", help="comma-separated scenario ids")
    p.add_argument("--strict", action="store_true", help="local agent with STRICT_TOOLS=1")
    p.add_argument("--url", default="", help="test an agent over HTTP: a URL or a JSON config file (see checker/targets.py)")
    p.add_argument("--preset", default=None, choices=sorted(PRESETS), help="API shape of --url: vvi, n8n, voiceflow, webhook")
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--out", default="reports")
    args = p.parse_args(argv)

    scenarios = [s for s in SCENARIOS if not args.only or s["id"] in args.only.split(",")]
    if not scenarios:
        raise SystemExit("No scenarios match --only. Ids: " + ", ".join(s["id"] for s in SCENARIOS))
    client = client or make_client()
    target = target or (load_target(args.url, args.preset) if args.url else LocalTarget(strict=True if args.strict else None))
    usage = SafeUsage()
    jobs = [(s, n) for s in scenarios for n in range(1, args.runs + 1)]
    print(f"Проверяю {target.name}: {len(scenarios)} сценариев × {args.runs} = {len(jobs)} разговоров…")

    results, done = [], 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futures = [ex.submit(run_one, s, n, target, client, usage) for s, n in jobs]
        for f in futures:
            r = f.result()
            results.append(r)
            done += 1
            mark = "✓" if r["passed"] else "✗"
            print(f"  [{done}/{len(jobs)}] {mark} {r['scenario']} #{r['run']}: {r['score']}/100" + (f"  ({r['error']})" if r.get("error") else ""))

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    # raw conversations first: if anything below fails, the paid run is not lost
    (out_dir / "_last_raw.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = summarize(results, scenarios)
    prev = find_previous(out_dir, target.name)
    path, avg, passed, total = write_report(results, rows, usage, args, target.name, out_dir)
    if prev:
        diff = compare(json.loads(prev.read_text(encoding="utf-8")), {"summary": rows})
        text = render_compare(diff, prev.stem)
        path.write_text(path.read_text(encoding="utf-8").replace("## Токены", text + "\n## Токены", 1), encoding="utf-8")
        print("\n" + text)
    print(f"\nИтог: {avg}/100, пройдено {passed} из {total}")
    for r in rows:
        print(f"  {r['passed']}/{r['runs']}  {r['avg']:>3}  {r['title']}")
    print(f"\nОтчёт: {path}")
    return results


if __name__ == "__main__":
    main()
