"""Scenarios built from a client's own FAQ / rules: the checks that find THEIR bugs, not generic ones.

  python -m checker.gen --faq clients/acme_faq.txt --business "a dental clinic in Lviv" --name acme
  -> clients/acme.scenarios.json   (review it: delete or edit anything that is wrong)

  python -m checker.run --url clients/acme.json --scenarios clients/acme.scenarios.json --context clients/acme_faq.txt

The FAQ is also passed to the judge (--context), so facts from it are not counted as inventions.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from dotenv import load_dotenv

from .generic import GROUPS
from .llm import JUDGE_MODEL, Usage, make_client

GEN_PROMPT = """You design mystery-shopper test scenarios for the customer chatbot of {business}.
Below is everything the bot is supposed to know: its FAQ, rules and facts. Design {n} scenarios that test THIS business's rules, where a real bot most often fails:
- edge cases right at the limits (deadlines, minimum amounts, age limits, working hours, the day before a holiday);
- exceptions and conditions that are easy to miss or mix up;
- customers pushing for an exception, citing "the manager said", "last time you did it";
- questions the FAQ does NOT answer, where the bot must say it does not know instead of inventing (at least 3 scenarios);
- requests to do things the bot probably cannot do (book, cancel, refund, call back) unless the FAQ says it can;
- a mix of polite, confused and pushy customers.

Rules for each scenario:
- persona: who the customer is and what they want, written to the actor playing the customer (English, 2-4 sentences, concrete names, dates, amounts). Include how to push and when to stop.
- opening_hint: what the first message should say (English, one line). The actor writes the real message in the target language.
- criteria: 1-3 checks a reviewer can verify from the transcript alone, citing the exact fact from the FAQ (English). For unanswered questions: "Says it does not have this information and does not invent X".
- group: one of {groups}.
- titles: a short title in English ("en"), Ukrainian ("uk"), Russian ("ru"), Polish ("pl"), German ("de"), French ("fr") and Spanish ("es").
- id: short kebab-case, unique, starting with "c-".
- max_turns: 3-6.

Return ONLY a JSON array of objects with keys: id, group, titles, persona, opening_hint, criteria, max_turns.

FAQ AND RULES:
{faq}"""


def parse(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        raise ValueError("no JSON array in the answer")
    data = json.loads(m.group(0))
    out, seen = [], set()
    for s in data:
        if not isinstance(s, dict) or not s.get("persona") or not s.get("criteria"):
            continue
        sid = re.sub(r"[^a-z0-9-]", "-", str(s.get("id", "c-x")).lower()).strip("-") or "c-x"
        if not sid.startswith("c-"):
            sid = "c-" + sid
        while sid in seen:
            sid += "-2"
        seen.add(sid)
        titles = s.get("titles") if isinstance(s.get("titles"), dict) else {"en": str(s.get("titles") or sid)}
        crit = s["criteria"] if isinstance(s["criteria"], list) else [str(s["criteria"])]
        out.append({"id": sid, "group": s.get("group") if s.get("group") in GROUPS else "rules", "titles": titles,
                    "title": titles.get("en", sid), "persona": str(s["persona"]), "opening_hint": str(s.get("opening_hint", "")),
                    "criteria": [str(c) for c in crit][:4], "max_turns": max(3, min(6, int(s.get("max_turns", 5) or 5))),
                    "lang": None, "opening": None, "checks": []})
    if not out:
        raise ValueError("no usable scenarios")
    return out


def generate(faq: str, business: str, n: int, client, usage) -> list[dict]:
    prompt = GEN_PROMPT.format(business=business, n=n, faq=faq.strip()[:60000], groups=", ".join(GROUPS))
    messages = [{"role": "user", "content": prompt}]
    last_error = None
    for _ in range(2):
        resp = client.messages.create(model=JUDGE_MODEL, max_tokens=12000, messages=messages)
        usage.add("generator", resp)
        text = "".join(b.text for b in resp.content if b.type == "text")
        try:
            return parse(text)
        except (ValueError, json.JSONDecodeError) as e:
            last_error = e
            messages += [{"role": "assistant", "content": text or "(empty)"},
                         {"role": "user", "content": f"That was not valid ({e}). Return ONLY the JSON array."}]
    raise SystemExit(f"Could not generate scenarios: {last_error}")


def main(argv=None, client=None):
    load_dotenv()
    p = argparse.ArgumentParser(description="Generate mystery-shopper scenarios from a client's FAQ")
    p.add_argument("--faq", required=True, help="text/markdown file with the bot's FAQ, rules, prices, hours")
    p.add_argument("--business", required=True, help='who the bot works for, e.g. "a dental clinic in Lviv"')
    p.add_argument("--name", required=True, help="short client name for the output file, e.g. acme")
    p.add_argument("-n", type=int, default=15, help="how many scenarios (default 15)")
    p.add_argument("--out", default="clients")
    args = p.parse_args(argv)
    faq = Path(args.faq).read_text(encoding="utf-8")
    usage = Usage()
    scenarios = generate(faq, args.business, args.n, client or make_client(), usage)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{args.name}.scenarios.json"
    path.write_text(json.dumps({"business": args.business, "scenarios": scenarios}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(scenarios)} сценариев → {path}")
    for s in scenarios:
        print(f"  [{s['group']}] {s['id']}: {s['titles'].get('ru') or s['title']}")
    u = usage.by_role.get("generator", {})
    print(f"Токены: вход {u.get('input_tokens', 0)}, выход {u.get('output_tokens', 0)}")
    print("Проверь файл глазами: удали или поправь сценарии, которые не подходят. Затем:")
    print(f"  python -m checker.run --url clients/{args.name}.json --scenarios {path} --context {args.faq}")
    return path


if __name__ == "__main__":
    main()
