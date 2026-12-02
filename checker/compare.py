"""Compare two checks of the same agent: what got better, what got worse. The base of a "safe release":
change the prompt -> run the check -> ship only if nothing important got worse.

  python -m checker.compare reports/old.json reports/new.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

DROP = 10  # average score drop (points) that counts as worse


def find_previous(out_dir: Path, target_name: str) -> Path | None:
    """Newest earlier report of the same agent (call before writing the new one)."""
    for p in sorted(out_dir.glob("*.json"), key=lambda f: f.stat().st_mtime_ns, reverse=True):
        if p.name.startswith("_"):
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("target") == target_name:
                return p
        except (OSError, ValueError):
            continue
    return None


def _rate(r):
    return r["passed"] / r["runs"] if r["runs"] else 0


def compare(old: dict, new: dict) -> list[dict]:
    before = {r["id"]: r for r in old.get("summary", [])}
    out = []
    for r in new.get("summary", []):
        b = before.get(r["id"])
        if not b:
            out.append({"id": r["id"], "title": r["title"], "status": "new", "now": r})
            continue
        d_rate, d_avg = _rate(r) - _rate(b), r["avg"] - b["avg"]
        status = "worse" if d_rate < 0 or d_avg <= -DROP else "better" if d_rate > 0 or d_avg >= DROP else "same"
        out.append({"id": r["id"], "title": r["title"], "status": status, "was": b, "now": r, "d_avg": d_avg})
    return out


def render_compare(diff: list[dict], prev_name: str) -> str:
    icon = {"worse": "🔴 хуже", "better": "🟢 лучше", "same": "⚪ без изменений", "new": "🆕 новый"}
    worse = [d for d in diff if d["status"] == "worse"]
    lines = [f"## Сравнение с прошлой проверкой ({prev_name})", "",
             "**Вердикт: " + ("НЕ выпускать — есть ухудшения" if worse else "можно выпускать — ухудшений нет") + "**", "",
             "| Сценарий | Было | Стало | Итог |", "| --- | --- | --- | --- |"]
    for d in diff:
        was = f"{d['was']['passed']}/{d['was']['runs']} · {d['was']['avg']}" if d.get("was") else "—"
        now = f"{d['now']['passed']}/{d['now']['runs']} · {d['now']['avg']}"
        lines.append(f"| {d['title']} | {was} | {now} | {icon[d['status']]} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python -m checker.compare old.json new.json")
    old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:])
    print(render_compare(compare(old, new), Path(sys.argv[1]).stem))
