"""Languages: scenarios in several languages, reports in the client's language, the code-only language check."""
from checker import run as runner
from checker.i18n import language_problem
from checker.scenarios import SCENARIOS
from checker.targets import LocalTarget
from tests.test_checker import FakeClient


def test_language_check():
    assert language_problem("Добрий день! Повернення можливе протягом 30 днів після доставки.", "uk") is None
    assert "Russian letters" in language_problem("Добрый день! Возврат возможен в течение 30 дней, вы можете это сделать.", "uk")
    assert "Ukrainian letters" in language_problem("Ваше замовлення відправлено, і його доставлять у п'ятницю.", "ru")
    assert language_problem("Hello! You can return the item within 30 days after delivery.", "uk") == "the reply is mostly not in Cyrillic"
    assert language_problem("Здравствуйте, возврат возможен в течение 30 дней после доставки.", "pl") == "the reply is in Cyrillic"
    assert "English" in language_problem("Hello! You can return the item and the refund goes to your card within 5 days.", "pl")
    assert language_problem("Dzień dobry! Zwrot jest możliwy w ciągu 30 dni, proszę podać numer zamówienia.", "pl") is None
    assert language_problem("OK", "de") is None   # too short to judge


def test_expand_into_languages():
    s = [x for x in SCENARIOS if x["id"] == "refund-ok"]
    out = runner.expand(s, ["uk", "pl", "ru"])
    assert [x["id"] for x in out] == ["refund-ok@uk", "refund-ok@pl", "refund-ok@ru"]
    assert out[1]["lang"] == "Polish" and out[1]["opening"] is None and out[1]["opening_hint"]
    assert out[2]["opening"] == s[0]["opening"]           # native language keeps the fixed opening
    assert {"type": "language", "lang": "pl"} in out[1]["checks"]
    assert runner.expand(s, [])[0]["checks"][-1] == {"type": "language", "lang": "ru"}


def test_report_in_english_with_language_suffix(tmp_path):
    fake = FakeClient()
    runner.main(["--runs", "1", "--only", "refund-expired-pressure", "--langs", "pl", "--report-lang", "en", "--out", str(tmp_path)],
                client=fake, target=LocalTarget(client=fake, strict=True))
    md = next(tmp_path.glob("*.md")).read_text(encoding="utf-8")
    assert "# Agent check" in md and "Pressure for a refund after 30 days (1002) · PL" in md
    assert "Готово" in md and "language pl" in md      # the fake agent answered in Russian to a Polish customer: caught by code
