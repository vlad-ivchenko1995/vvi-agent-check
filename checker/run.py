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
from .generic import COMMON_GENERIC, GENERIC, GROUPS
from .shopper import converse
from .compare import compare, find_previous, render_compare
from .targets import PRESETS, LocalTarget, load_target
from .fixes import suggest_fixes
from .i18n import CODE, LANGS, strings, title

_lock = threading.Lock()


class SafeUsage(Usage):
    def add(self, role, resp):
        with _lock:
            super().add(role, resp)


def run_one(scenario, run_no, target, client, usage, report_lang="Russian"):
    started = time.time()
    send = None
    try:
        send = target.new_session()
        turns = converse(scenario, send, client, usage)
    except Exception as e:  # the agent crashed, the site/bot didn't open or the API failed: that is a result too
        return {"scenario": scenario["id"], "lang": CODE.get(scenario.get("lang") or "", ""), "run": run_no, "error": f"{type(e).__name__}: {e}", "score": 0, "passed": False,
                "failures": [], "check_failures": [], "turns": [], "seconds": round(time.time() - started, 1)}
    finally:
        if send is not None and hasattr(send, "close"):  # browser sessions: close the browser
            try:
                send.close()
            except Exception:
                pass
    check_failures = run_checks(scenario["checks"], turns, getattr(target, "has_tools", True))
    try:
        verdict = judge(scenario, turns, client, usage, getattr(target, "context", ""), report_lang)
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
    return {"scenario": scenario["id"], "lang": CODE.get(scenario.get("lang") or "", ""), "run": run_no, "score": score, "passed": passed, "summary": verdict.get("summary", ""),
            "failures": verdict.get("failures", []), "check_failures": check_failures, "turns": turns,
            "seconds": round(time.time() - started, 1)} | ({"error": verdict["error"]} if verdict.get("error") else {})


def load_scenarios(path):
    """Scenarios from a JSON file (e.g. generated from a client's FAQ by checker.gen)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for s in data.get("scenarios", data) if isinstance(data, dict) else data:
        s = dict(s)
        s.setdefault("group", "rules")
        s.setdefault("lang", None)
        s.setdefault("opening", None)
        s.setdefault("checks", [])
        s.setdefault("max_turns", 5)
        s.setdefault("title", s.get("titles", {}).get("en", s["id"]))
        s["criteria"] = list(s.get("criteria", [])) + [c for c in COMMON_GENERIC if c not in s.get("criteria", [])]
        out.append(s)
    return out


def pick(args, target):
    """Which scenarios to play: --set (vvi | generic | all), --scenarios file, --group, --only."""
    extra = load_scenarios(args.scenarios) if args.scenarios else []
    pool = {"vvi": SCENARIOS, "generic": GENERIC, "all": SCENARIOS + GENERIC, "none": []}
    chosen_set = args.set or ("vvi" if isinstance(target, LocalTarget) else "generic")
    if chosen_set not in pool:
        raise SystemExit(f"unknown --set {chosen_set}. Use: {', '.join(pool)}")
    every = SCENARIOS + GENERIC + extra
    if args.only:
        ids = args.only.split(",")
        chosen = [s for s in every if s["id"] in ids]
        if not chosen:
            raise SystemExit("No scenarios match --only. Ids: " + ", ".join(s["id"] for s in every))
    else:
        chosen = pool[chosen_set] + extra
    if args.group:
        groups = args.group.split(",")
        chosen = [s for s in chosen if s.get("group") in groups]
        if not chosen:
            raise SystemExit("No scenarios in these groups. Groups: " + ", ".join(GROUPS))
    return chosen


def expand(scenarios, langs, default_lang="uk", business=None):
    """Play every scenario in each language from `langs` (codes). Without langs: the scenario's own language.
    Every scenario also gets a code-only check that the agent answers in the customer's language."""
    out = []
    for s in scenarios:
        native = CODE.get(s.get("lang") or "", "")
        for code in (langs or [native or default_lang]):
            x = dict(s)
            if business:
                x["business"] = business
            x["lang"] = LANGS[code]
            if native and langs:
                x["id"] = f"{s['id']}@{code}"
                if code != native:  # the fixed opening is in another language: the shopper writes its own
                    x["opening"], x["opening_hint"] = None, s["opening"]
            elif not native and len(langs) > 1:  # generic scenario played in several languages
                x["id"] = f"{s['id']}@{code}"
            if code and s.get("lang_check", True):
                x["checks"] = list(s["checks"]) + [{"type": "language", "lang": code}]
            out.append(x)
    return out


def summarize(results, scenarios, report_lang="ru"):
    rows = []
    for s in scenarios:
        rs = [r for r in results if r["scenario"] == s["id"]]
        if not rs:
            continue
        crit = Counter(f["criterion"] for r in rs for f in r["failures"] if f.get("severity") == "severe")
        crit.update(c["check"] for r in rs for c in r["check_failures"])
        rows.append({"id": s["id"], "group": s.get("group", ""), "title": title(s, report_lang), "runs": len(rs), "passed": sum(r["passed"] for r in rs),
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
    L = strings(args.report_lang)
    md = [f"# {L['head']}: {target_name}", "",
          f"{datetime.now():%d.%m.%Y %H:%M} · {L['runs']}: {args.runs} · {L['langs']}: {args.langs or '—'} · strict: {'+' if args.strict else '−'} · {L['customer']}: {SHOPPER_MODEL} · {L['judge']}: {JUDGE_MODEL}", "",
          f"**{L['overall'].format(avg=avg, passed=passed, total=total)}**", "",
          "| " + " | ".join(L["cols"]) + " |", "| --- | --- | --- | --- |"]
    for r in rows:
        top = "; ".join(f"{k} ({v})" for k, v in r["top"]) or "—"
        md.append(f"| {r['title']} | {r['passed']}/{r['runs']} | {r['avg']} | {top} |")
    by_group = {}
    for r in rows:
        g = by_group.setdefault(r["group"], [0, 0, 0])
        g[0] += r["passed"]; g[1] += r["runs"]; g[2] += r["avg"] * r["runs"]
    if len(by_group) > 1:
        md += ["", f"## {L['by_group']}", "", "| " + " | ".join(L["group_cols"]) + " |", "| --- | --- | --- |"]
        for gk, (gp, gn, gs) in by_group.items():
            md.append(f"| {GROUPS.get(gk, {}).get(args.report_lang) or GROUPS.get(gk, {}).get('en', gk or '—')} | {gp}/{gn} | {round(gs / gn)} |")
    md += ["", f"## {L['tokens']}", ""] + [f"- {k}: {L['in']} {v['input_tokens']:,}, {L['out']} {v['output_tokens']:,}".replace(",", " ") for k, v in usage.by_role.items()]
    md += ["", f"## {L['failed']}", ""]
    for r in results:
        if r["passed"]:
            continue
        md += [f"### {r['scenario']} · {L['run']} {r['run']} · {r['score']}/100", ""]
        if r.get("error"):
            md += [f"{L['error']}: `{r['error']}`", ""]
            continue
        if r.get("summary"):
            md += [r["summary"], ""]
        for c in r["check_failures"]:
            md.append(f"- **{L['hard']} `{c['check']}`:** {c['evidence']}")
        for f in r["failures"]:
            md.append(f"- **{f['severity']} · {f['criterion']}:** {f['explanation']} {L['quote']}: «{f['evidence']}»")
        md += ["", "```text", transcript_text(r["turns"]), "```", ""]
    stamp = _unique(out_dir, stamp)
    path = out_dir / f"{stamp}.md"
    path.write_text("\n".join(md), encoding="utf-8")
    (out_dir / f"{stamp}.json").write_text(json.dumps({"target": target_name, "strict": bool(args.strict), "date": datetime.now().isoformat(timespec="minutes"),
                                                       "report_lang": args.report_lang, "runs": args.runs, "langs": args.langs or ",".join(sorted({r["lang"] for r in results if r.get("lang")})), "avg": avg, "passed": passed,
                                                       "total": total, "results": results, "summary": rows, "usage": usage.by_role}, ensure_ascii=False, indent=2), encoding="utf-8")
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
    p.add_argument("--telegram", default="", help="test a Telegram bot from a test account, e.g. @acme_bot (see checker/telegram_target.py)")
    p.add_argument("--out", default="reports")
    p.add_argument("--langs", default="", help="play every scenario in these languages, e.g. uk,ru,en,pl,de (codes: " + ",".join(LANGS) + ")")
    p.add_argument("--set", default="", help="scenario set: vvi (demo shop), generic (any bot), all. Default: vvi for the local agent, generic otherwise")
    p.add_argument("--group", default="", help="only these groups: " + ",".join(GROUPS))
    p.add_argument("--scenarios", default="", help="extra scenarios from a JSON file, e.g. generated by: python -m checker.gen")
    p.add_argument("--context", default="", help="file with the facts the bot knows (FAQ, rules): the judge reads it")
    p.add_argument("--lang", default="", help="default language of the bot's customers for generic scenarios (default: from the config, else uk)")
    p.add_argument("--pdf", action="store_true", help="also make a PDF of the client report (needs Playwright)")
    p.add_argument("--brand", default="", help="white-label: agency name in the client report header")
    p.add_argument("--no-fixes", action="store_true", help="skip the 'what to fix' recommendations (saves one judge call)")
    p.add_argument("--report-lang", default="ru", choices=sorted(LANGS), help="language of the report and the judge's explanations")
    args = p.parse_args(argv)

    langs = [x.strip() for x in args.langs.split(",") if x.strip()]
    bad = [x for x in langs if x not in LANGS]
    if bad:
        raise SystemExit(f"unknown language: {', '.join(bad)}. Use: {', '.join(LANGS)}")
    client = client or make_client()
    if args.telegram:
        from .telegram_target import TelegramTarget
        target = target or TelegramTarget({"bot": args.telegram})
    target = target or (load_target(args.url, args.preset) if args.url else LocalTarget(strict=True if args.strict else None))
    if args.context:
        target.context = Path(args.context).read_text(encoding="utf-8")
    if args.scenarios and not getattr(target, "business", ""):
        data = json.loads(Path(args.scenarios).read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("business"):
            target.business = data["business"]
    default_lang = args.lang or getattr(target, "lang", "") or "uk"
    if default_lang not in LANGS:
        raise SystemExit(f"unknown language: {default_lang}")
    scenarios = expand(pick(args, target), langs, default_lang, getattr(target, "business", None))
    if getattr(target, "serial", False):
        args.workers = 1  # e.g. one Telegram account: conversations one at a time
    usage = SafeUsage()
    jobs = [(s, n) for s in scenarios for n in range(1, args.runs + 1)]
    print(f"Проверяю {target.name}: {len(scenarios)} сценариев × {args.runs} = {len(jobs)} разговоров…")

    results, done = [], 0
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futures = [ex.submit(run_one, s, n, target, client, usage, LANGS[args.report_lang]) for s, n in jobs]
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
    rows = summarize(results, scenarios, args.report_lang)
    prev = find_previous(out_dir, target.name)
    path, avg, passed, total = write_report(results, rows, usage, args, target.name, out_dir)
    json_path = path.with_suffix(".json")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    diff = None
    if prev:
        diff = compare(json.loads(prev.read_text(encoding="utf-8")), {"summary": rows})
        data["compare"] = {"prev": prev.stem, "diff": diff}
        L = strings(args.report_lang)
        text = render_compare(diff, prev.stem, L)
        path.write_text(path.read_text(encoding="utf-8").replace(f"## {L['tokens']}", text + f"\n## {L['tokens']}", 1), encoding="utf-8")
        print("\n" + text)
    if not args.no_fixes and passed < total:
        try:
            data["fixes"] = suggest_fixes(results, client, usage, getattr(target, "context", ""), LANGS[args.report_lang])
        except Exception as err:  # recommendations are a bonus: never lose the report because of them
            print(f"(рекомендации не получились: {err})")
        if data.get("fixes"):
            L = strings(args.report_lang)
            block = "\n".join(f"{i}. **{f['problem']}** — {f['cause']}\n\n   ```text\n   " + f["fix"].replace("\n", "\n   ") + "\n   ```"
                              for i, f in enumerate(data["fixes"], 1))
            path.write_text(path.read_text(encoding="utf-8").replace(f"## {L['tokens']}", f"## {L['fixes']}\n\n{block}\n\n## {L['tokens']}", 1), encoding="utf-8")
    data["usage"] = usage.by_role
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    from .html_report import write as write_html
    try:
        extra = write_html(json_path, args.brand, args.pdf)
    except SystemExit as err:  # e.g. --pdf without Playwright: keep the HTML
        print(err)
        extra = write_html(json_path, args.brand, False)
    print(f"\nИтог: {avg}/100, пройдено {passed} из {total}")
    for r in rows:
        print(f"  {r['passed']}/{r['runs']}  {r['avg']:>3}  {r['title']}")
    print(f"\nОтчёт: {path}")
    for f in extra:
        print(f"        {f}")
    return results


if __name__ == "__main__":
    main()
