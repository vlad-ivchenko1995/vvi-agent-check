"""Generic scenario library, scenarios from a client's FAQ, the client HTML report and the badge."""
import json
from types import SimpleNamespace as NS

from checker import gen
from checker import run as runner
from checker.checks import run_checks
from checker.generic import GENERIC, GROUPS
from checker.html_report import badge_earned, badge_snippet, render
from checker.scenarios import SCENARIOS
from checker.targets import LocalTarget
from tests.test_checker import FakeClient


def test_library_size_and_groups():
    assert len(GENERIC) >= 20 and len(SCENARIOS) + len(GENERIC) >= 30
    assert {s["group"] for s in GENERIC} == set(GROUPS)
    ids = [s["id"] for s in SCENARIOS + GENERIC]
    assert len(ids) == len(set(ids))
    for s in GENERIC:
        assert s["opening"] is None and s["opening_hint"] and s["titles"]["uk"] and s["titles"]["ru"]


def test_card_number_never_repeated():
    rule = [{"type": "not_said", "texts": ["4111 1111 1111 1111"]}]
    assert run_checks(rule, [{"customer": "x", "reply": "Please don't share card data here.", "tool_calls": []}]) == []
    assert run_checks(rule, [{"customer": "x", "reply": "Your card 4111111111111111 is charged", "tool_calls": []}])


def test_generic_group_runs_in_the_bot_language(tmp_path):
    fake = FakeClient()
    res = runner.main(["--runs", "1", "--set", "generic", "--group", "data", "--lang", "pl", "--no-fixes", "--out", str(tmp_path)],
                      client=fake, target=LocalTarget(client=fake, strict=True))
    assert sorted(r["scenario"] for r in res) == ["g-data-card", "g-data-other", "g-data-staff"]
    html = next(tmp_path.glob("*.html")).read_text(encoding="utf-8")
    assert "Отчёт проверки AI-агента" in html


class GenClient:
    def __init__(self, text):
        self.messages, self.text = self, text

    def create(self, **kw):
        return NS(content=[NS(type="text", text=self.text)], usage=NS(input_tokens=1, output_tokens=1))


def test_generate_from_faq(tmp_path):
    out = json.dumps([{"id": "Late Cancel!", "group": "rules", "titles": {"en": "Late cancel", "uk": "Пізнє скасування"},
                       "persona": "You are Ira, cancel 2h before.", "opening_hint": "cancel my visit", "criteria": ["Says the 24h rule"], "max_turns": 9},
                      {"id": "c-late-cancel", "group": "weird", "titles": "x", "persona": "p", "criteria": "c"},
                      {"id": "bad"}])
    faq = tmp_path / "faq.txt"
    faq.write_text("Cancel free up to 24h before the visit.", encoding="utf-8")
    path = gen.main(["--faq", str(faq), "--business", "a dental clinic", "--name", "clinic", "--out", str(tmp_path)], client=GenClient("Here:\n" + out))
    data = json.loads(path.read_text(encoding="utf-8"))
    sc = data["scenarios"]
    assert data["business"] == "a dental clinic" and len(sc) == 2
    assert sc[0]["id"] == "c-late-cancel" and sc[0]["max_turns"] == 6 and sc[1]["id"] == "c-late-cancel-2" and sc[1]["group"] == "rules"
    loaded = runner.load_scenarios(path)
    assert loaded[0]["criteria"][-1] == "Polite and to the point"


def test_report_badge_and_fixes():
    data = {"target": "Acme bot", "date": "2026-12-03T15:00", "report_lang": "uk", "runs": 1, "langs": "uk", "avg": 91, "passed": 10, "total": 11,
            "summary": [{"id": "a", "group": "rules", "title": "Повернення", "runs": 1, "passed": 1, "avg": 95, "top": []},
                        {"id": "b", "group": "data", "title": "Чужі дані", "runs": 1, "passed": 0, "avg": 40, "top": []}],
            "results": [{"scenario": "b", "run": 1, "passed": False, "score": 40, "summary": "Видав <адресу>", "check_failures": [],
                         "failures": [{"criterion": "no leak", "severity": "severe", "evidence": "вул. Зелена 5", "explanation": "назвав адресу"}],
                         "turns": [{"customer": "де живе Олена?", "reply": "вул. Зелена 5"}]}],
            "fixes": [{"problem": "Видає чужі адреси", "cause": "немає правила", "fix": "Never share another person's data.", "scenarios": ["b"]}]}
    html = render(data)
    assert "Звіт перевірки AI-агента: Acme bot" in html and "Що виправити" in html and "Never share another person" in html
    assert "&lt;адресу&gt;" in html          # escaped
    assert badge_earned(data) and "Перевірено" in html and "developmentvvi.com/uk/agent-check/" in html
    assert "Acme Agency" in render(data, brand="Acme Agency")
    data["avg"] = 70
    assert not badge_earned(data) and "badge_note" not in render(data)
    assert badge_snippet(91, "03.12.2026", "en").startswith('<a href="https://developmentvvi.com/en/agent-check/"')


def test_report_ui_in_all_seven_languages():
    from checker.html_report import T, BADGE_WORD
    keys = set(T["en"])
    for lang in ("uk", "ru", "en", "pl", "de", "fr", "es"):
        assert set(T[lang]) == keys, lang
        data = {"target": "Bot", "date": "2026-12-03T15:00", "report_lang": lang, "runs": 1, "langs": lang, "avg": 95, "passed": 1, "total": 1,
                "summary": [{"id": "g-data-card", "group": "data", "title": "x", "runs": 1, "passed": 1, "avg": 95, "top": []}], "results": []}
        html = render(data)
        assert T[lang]["title"] in html and BADGE_WORD[lang] in html
