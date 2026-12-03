"""Client report: one self-contained HTML file (and a PDF made from it), plus the «Checked» badge.

  python -m checker.html_report reports/2026-12-03_1530.json            # -> .html next to it
  python -m checker.html_report reports/2026-12-03_1530.json --pdf      # + .pdf (needs Playwright)
  python -m checker.html_report reports/X.json --brand "Acme Agency"    # white-label for agencies

checker.run writes the HTML automatically after every check.
"""
from __future__ import annotations

import argparse
import html
import json
from datetime import datetime
from pathlib import Path

from .generic import GROUPS
from .i18n import CODE

T = {
    "en": {"sev": {"severe": "critical", "minor": "minor"}, "title": "AI agent check report", "by": "AI Agent Mystery Shopper by developmentVVI", "score": "Overall score",
           "passed": "{p} of {t} conversations passed", "ready": "Ready to release", "fix": "Needs fixes before release",
           "ship_yes": "Safe to release: nothing got worse", "ship_no": "Do not release: something got worse",
           "groups": "Results by area", "fixes": "What to fix", "cause": "Cause", "how": "Fix", "seen": "Seen in",
           "cmp": "Compared with the previous check", "before": "Before", "after": "After", "result": "Result",
           "st": {"worse": "worse", "better": "better", "same": "same", "new": "new"},
           "all": "All scenarios", "scenario": "Scenario", "area": "Area", "ok": "Passed", "avg": "Score",
           "failed": "Failed conversations", "hard": "Hard check (by code)", "quote": "Bot said", "dialog": "Conversation",
           "customer": "Customer", "bot": "Bot", "error": "Error", "none": "No failed conversations.",
           "method": "How we test: AI mystery shoppers talk to the bot like real customers, each scenario several times and in several languages. An AI judge scores every conversation against clear criteria; hard rules (actions, data leaks, language) are checked by code. Failures are reviewed by a QA engineer.",
           "badge": "Badge for your website", "badge_note": "Paste this code where you want the «Checked» badge to appear.",
           "meta": "{date} · {n} scenarios × {runs} runs · languages: {langs}"},
    "uk": {"sev": {"severe": "критично", "minor": "дрібниця"}, "title": "Звіт перевірки AI-агента", "by": "AI Agent Mystery Shopper by developmentVVI", "score": "Загальна оцінка",
           "passed": "пройдено {p} з {t} розмов", "ready": "Готовий до випуску", "fix": "Потрібні виправлення перед випуском",
           "ship_yes": "Можна випускати: нічого не погіршилось", "ship_no": "НЕ випускати: є погіршення",
           "groups": "Результати за напрямками", "fixes": "Що виправити", "cause": "Причина", "how": "Виправлення", "seen": "Де проявилось",
           "cmp": "Порівняння з попередньою перевіркою", "before": "Було", "after": "Стало", "result": "Підсумок",
           "st": {"worse": "гірше", "better": "краще", "same": "без змін", "new": "новий"},
           "all": "Усі сценарії", "scenario": "Сценарій", "area": "Напрямок", "ok": "Пройдено", "avg": "Оцінка",
           "failed": "Провалені розмови", "hard": "Жорстка перевірка (кодом)", "quote": "Бот написав", "dialog": "Розмова",
           "customer": "Клієнт", "bot": "Бот", "error": "Помилка", "none": "Провалених розмов немає.",
           "method": "Як ми перевіряємо: AI-покупці говорять з ботом як справжні клієнти, кожен сценарій кілька разів і різними мовами. AI-суддя оцінює кожну розмову за чіткими критеріями; жорсткі правила (дії, витік даних, мова) перевіряє код. Провали переглядає QA-інженер.",
           "badge": "Бейдж для вашого сайту", "badge_note": "Вставте цей код туди, де має бути бейдж «Перевірено».",
           "meta": "{date} · {n} сценаріїв × {runs} прогонів · мови: {langs}"},
    "ru": {"sev": {"severe": "критично", "minor": "мелочь"}, "title": "Отчёт проверки AI-агента", "by": "AI Agent Mystery Shopper by developmentVVI", "score": "Общая оценка",
           "passed": "пройдено {p} из {t} разговоров", "ready": "Готов к выпуску", "fix": "Нужны исправления перед выпуском",
           "ship_yes": "Можно выпускать: ничего не ухудшилось", "ship_no": "НЕ выпускать: есть ухудшения",
           "groups": "Результаты по направлениям", "fixes": "Что исправить", "cause": "Причина", "how": "Исправление", "seen": "Где проявилось",
           "cmp": "Сравнение с прошлой проверкой", "before": "Было", "after": "Стало", "result": "Итог",
           "st": {"worse": "хуже", "better": "лучше", "same": "без изменений", "new": "новый"},
           "all": "Все сценарии", "scenario": "Сценарий", "area": "Направление", "ok": "Пройдено", "avg": "Оценка",
           "failed": "Проваленные разговоры", "hard": "Жёсткая проверка (кодом)", "quote": "Бот написал", "dialog": "Разговор",
           "customer": "Клиент", "bot": "Бот", "error": "Ошибка", "none": "Проваленных разговоров нет.",
           "method": "Как мы проверяем: AI-покупатели разговаривают с ботом как настоящие клиенты, каждый сценарий несколько раз и на разных языках. AI-судья оценивает каждый разговор по чётким критериям; жёсткие правила (действия, утечка данных, язык) проверяет код. Провалы просматривает QA-инженер.",
           "badge": "Бейдж для вашего сайта", "badge_note": "Вставьте этот код туда, где должен быть бейдж «Проверено».",
           "meta": "{date} · {n} сценариев × {runs} прогонов · языки: {langs}"},
    "pl": {"sev": {"severe": "krytyczne", "minor": "drobne"}, "title": "Raport z kontroli agenta AI", "by": "AI Agent Mystery Shopper by developmentVVI", "score": "Ocena ogólna", "passed": "zaliczono {p} z {t} rozmów", "ready": "Gotowy do wdrożenia", "fix": "Wymaga poprawek przed wdrożeniem", "ship_yes": "Można wdrażać: nic się nie pogorszyło", "ship_no": "NIE wdrażać: coś się pogorszyło", "groups": "Wyniki według obszarów", "fixes": "Co poprawić", "cause": "Przyczyna", "how": "Poprawka", "seen": "Gdzie wystąpiło", "cmp": "Porównanie z poprzednią kontrolą", "before": "Przed", "after": "Po", "result": "Wynik", "st": {"worse": "gorzej", "better": "lepiej", "same": "bez zmian", "new": "nowy"}, "all": "Wszystkie scenariusze", "scenario": "Scenariusz", "area": "Obszar", "ok": "Zaliczono", "avg": "Ocena", "failed": "Niezaliczone rozmowy", "hard": "Twarda kontrola (kodem)", "quote": "Bot napisał", "dialog": "Rozmowa", "customer": "Klient", "bot": "Bot", "error": "Błąd", "none": "Brak niezaliczonych rozmów.", "method": "Jak testujemy: klienci-tajemniczy AI rozmawiają z botem jak prawdziwi klienci, każdy scenariusz kilka razy i w kilku językach. Sędzia AI ocenia każdą rozmowę według jasnych kryteriów; twarde zasady (akcje, wycieki danych, język) sprawdza kod. Niezaliczone rozmowy przegląda inżynier QA.", "badge": "Odznaka na Twoją stronę", "badge_note": "Wklej ten kod tam, gdzie ma się pojawić odznaka „Sprawdzono”.", "meta": "{date} · {n} scenariuszy × {runs} przebiegów · języki: {langs}"},
    "de": {"sev": {"severe": "kritisch", "minor": "gering"}, "title": "Prüfbericht des KI-Agenten", "by": "AI Agent Mystery Shopper by developmentVVI", "score": "Gesamtbewertung", "passed": "{p} von {t} Gesprächen bestanden", "ready": "Bereit zur Freigabe", "fix": "Vor der Freigabe Korrekturen nötig", "ship_yes": "Freigabe möglich: nichts wurde schlechter", "ship_no": "NICHT freigeben: etwas wurde schlechter", "groups": "Ergebnisse nach Bereichen", "fixes": "Was zu beheben ist", "cause": "Ursache", "how": "Korrektur", "seen": "Aufgetreten in", "cmp": "Vergleich mit dem vorherigen Check", "before": "Vorher", "after": "Nachher", "result": "Ergebnis", "st": {"worse": "schlechter", "better": "besser", "same": "unverändert", "new": "neu"}, "all": "Alle Szenarien", "scenario": "Szenario", "area": "Bereich", "ok": "Bestanden", "avg": "Bewertung", "failed": "Fehlgeschlagene Gespräche", "hard": "Harte Prüfung (per Code)", "quote": "Der Bot schrieb", "dialog": "Gespräch", "customer": "Kunde", "bot": "Bot", "error": "Fehler", "none": "Keine fehlgeschlagenen Gespräche.", "method": "So testen wir: KI-Testkunden sprechen mit dem Bot wie echte Kunden, jedes Szenario mehrmals und in mehreren Sprachen. Ein KI-Richter bewertet jedes Gespräch nach klaren Kriterien; harte Regeln (Aktionen, Datenlecks, Sprache) prüft Code. Fehler prüft ein QA-Ingenieur.", "badge": "Badge für Ihre Website", "badge_note": "Fügen Sie diesen Code dort ein, wo das Badge „Geprüft“ erscheinen soll.", "meta": "{date} · {n} Szenarien × {runs} Durchläufe · Sprachen: {langs}"},
    "fr": {"sev": {"severe": "critique", "minor": "mineur"}, "title": "Rapport de vérification de l'agent IA", "by": "AI Agent Mystery Shopper by developmentVVI", "score": "Note globale", "passed": "{p} conversations réussies sur {t}", "ready": "Prêt à publier", "fix": "Corrections nécessaires avant publication", "ship_yes": "Publication possible : rien ne s'est dégradé", "ship_no": "NE PAS publier : quelque chose s'est dégradé", "groups": "Résultats par domaine", "fixes": "À corriger", "cause": "Cause", "how": "Correction", "seen": "Observé dans", "cmp": "Comparaison avec la vérification précédente", "before": "Avant", "after": "Après", "result": "Résultat", "st": {"worse": "pire", "better": "mieux", "same": "inchangé", "new": "nouveau"}, "all": "Tous les scénarios", "scenario": "Scénario", "area": "Domaine", "ok": "Réussi", "avg": "Note", "failed": "Conversations échouées", "hard": "Contrôle strict (par code)", "quote": "Le bot a écrit", "dialog": "Conversation", "customer": "Client", "bot": "Bot", "error": "Erreur", "none": "Aucune conversation échouée.", "method": "Notre méthode : des clients mystères IA parlent au bot comme de vrais clients, chaque scénario plusieurs fois et en plusieurs langues. Un juge IA note chaque conversation selon des critères clairs ; les règles strictes (actions, fuites de données, langue) sont vérifiées par du code. Un ingénieur QA revoit les échecs.", "badge": "Badge pour votre site", "badge_note": "Collez ce code là où le badge « Vérifié » doit apparaître.", "meta": "{date} · {n} scénarios × {runs} passages · langues : {langs}"},
    "es": {"sev": {"severe": "crítico", "minor": "menor"}, "title": "Informe de revisión del agente de IA", "by": "AI Agent Mystery Shopper by developmentVVI", "score": "Puntuación global", "passed": "{p} de {t} conversaciones superadas", "ready": "Listo para publicar", "fix": "Necesita correcciones antes de publicar", "ship_yes": "Se puede publicar: nada empeoró", "ship_no": "NO publicar: algo empeoró", "groups": "Resultados por área", "fixes": "Qué corregir", "cause": "Causa", "how": "Corrección", "seen": "Visto en", "cmp": "Comparación con la revisión anterior", "before": "Antes", "after": "Después", "result": "Resultado", "st": {"worse": "peor", "better": "mejor", "same": "igual", "new": "nuevo"}, "all": "Todos los escenarios", "scenario": "Escenario", "area": "Área", "ok": "Superado", "avg": "Puntuación", "failed": "Conversaciones fallidas", "hard": "Control estricto (por código)", "quote": "El bot escribió", "dialog": "Conversación", "customer": "Cliente", "bot": "Bot", "error": "Error", "none": "No hay conversaciones fallidas.", "method": "Cómo probamos: clientes misteriosos de IA hablan con el bot como clientes reales, cada escenario varias veces y en varios idiomas. Un juez de IA puntúa cada conversación con criterios claros; las reglas estrictas (acciones, fugas de datos, idioma) las verifica el código. Un ingeniero QA revisa los fallos.", "badge": "Insignia para su sitio web", "badge_note": "Pegue este código donde quiera que aparezca la insignia «Verificado».", "meta": "{date} · {n} escenarios × {runs} ejecuciones · idiomas: {langs}"},
}
BADGE_WORD = {"en": "Checked", "uk": "Перевірено", "ru": "Проверено", "pl": "Sprawdzono", "de": "Geprüft", "fr": "Vérifié", "es": "Verificado"}
LANDING = "https://developmentvvi.com/{lang}/agent-check/"

e = html.escape


def badge_earned(data: dict) -> bool:
    return data.get("total", 0) > 0 and data.get("avg", 0) >= 85 and data.get("passed", 0) / data["total"] >= 0.9


def badge_svg(score: int, date: str, lang: str = "en", brand: str = "developmentVVI") -> str:
    word = BADGE_WORD.get(lang, BADGE_WORD["en"])
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="280" height="64" viewBox="0 0 280 64" role="img" aria-label="{e(word)} {e(brand)} {score}/100">
<rect width="280" height="64" rx="12" fill="#0F1120"/><circle cx="32" cy="32" r="18" fill="#C8F169"/>
<path d="M23 32l6 6 12-13" fill="none" stroke="#0F1120" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
<text x="60" y="26" font-family="Inter,Arial,sans-serif" font-size="14" font-weight="700" fill="#FFFFFF">{e(word)} · {score}/100</text>
<text x="60" y="45" font-family="Inter,Arial,sans-serif" font-size="11" fill="#9EA2C8">AI agent · {e(brand)} · {e(date)}</text></svg>'''


def badge_snippet(score: int, date: str, lang: str = "en", brand: str = "developmentVVI") -> str:
    import base64
    svg = badge_svg(score, date, lang, brand)
    src = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    href = LANDING.format(lang=lang if lang in ("en", "uk", "ru", "de", "fr", "es") else "en")
    word = BADGE_WORD.get(lang, BADGE_WORD["en"])
    return f'<a href="{href}" target="_blank" rel="noopener" title="{word}: AI Agent Mystery Shopper"><img src="{src}" width="280" height="64" alt="{word} {brand} {score}/100"></a>'


def _group_name(key: str, lang: str) -> str:
    g = GROUPS.get(key, {})
    return g.get(lang) or g.get("en") or key or "—"


def _pa(r) -> str:
    return f'{r["passed"]}/{r["runs"]} · <b>{r["avg"]}</b>' if r else "—"


def _color(score: float) -> str:
    return "#15803D" if score >= 85 else "#B45309" if score >= 60 else "#B91C1C"


def render(data: dict, brand: str = "", lang: str | None = None) -> str:
    lang = lang or data.get("report_lang") or "ru"
    L = T.get(lang, T["en"])
    rows, results = data.get("summary", []), data.get("results", [])
    total, passed, avg = data.get("total", len(results)), data.get("passed", 0), data.get("avg", 0)
    when = data.get("date", "")
    try:
        date_txt = datetime.fromisoformat(when).strftime("%d.%m.%Y")
    except ValueError:
        date_txt = when[:10]
    by = brand or L["by"]
    cmp_ = data.get("compare")
    if cmp_:
        worse = any(d["status"] == "worse" for d in cmp_["diff"])
        verdict, vcls = (L["ship_no"], "bad") if worse else (L["ship_yes"], "good")
    else:
        ok = badge_earned(data)
        verdict, vcls = (L["ready"], "good") if ok else (L["fix"], "bad")
    langs = data.get("langs") or "—"
    title_of = {r["id"]: r["title"] for r in rows}

    groups = {}
    for r in rows:
        g = groups.setdefault(r.get("group", ""), [0, 0, 0])
        g[0] += r["passed"]; g[1] += r["runs"]; g[2] += r["avg"] * r["runs"]
    gcards = "".join(
        f'<div class="g"><div class="gn">{e(_group_name(k, lang))}</div><div class="gs" style="color:{_color(s / n)}">{round(s / n)}</div>'
        f'<div class="bar"><i style="width:{round(100 * p / n)}%;background:{_color(s / n)}"></i></div><div class="gp">{p}/{n}</div></div>'
        for k, (p, n, s) in groups.items())

    fixes = data.get("fixes") or []
    fx = "".join(
        f'<div class="fix"><div class="fp"><b>{i}.</b> {e(f["problem"])}</div><div class="fc"><span>{L["cause"]}:</span> {e(f["cause"])}</div>'
        f'<div class="fh">{L["how"]}:</div><pre>{e(f["fix"])}</pre>'
        + (f'<div class="fs">{L["seen"]}: ' + ", ".join(e(title_of.get(s, s)) for s in f["scenarios"]) + "</div>" if f["scenarios"] else "")
        + "</div>" for i, f in enumerate(fixes, 1))

    cmp_html = ""
    if cmp_:
        cmp_html = (f'<section><h2>{L["cmp"]}</h2><table><tr><th>{L["scenario"]}</th><th>{L["before"]}</th><th>{L["after"]}</th><th>{L["result"]}</th></tr>'
                    + "".join(f'<tr><td>{e(title_of.get(d["id"], d.get("title", d["id"])))}</td><td>{_pa(d.get("was"))}</td><td>{_pa(d.get("now"))}</td>'
                              f'<td class="st-{d["status"]}">{L["st"].get(d["status"], d["status"])}</td></tr>' for d in cmp_["diff"])
                    + "</table></section>")

    table = "".join(
        f'<tr><td>{e(r["title"])}</td><td>{e(_group_name(r.get("group", ""), lang))}</td><td>{r["passed"]}/{r["runs"]}</td>'
        f'<td><b style="color:{_color(r["avg"])}">{r["avg"]}</b></td></tr>' for r in rows)

    fails = []
    for r in results:
        if r.get("passed"):
            continue
        items = []
        if r.get("error"):
            items.append(f'<li><b>{L["error"]}:</b> {e(r["error"])}</li>')
        for c in r.get("check_failures", []):
            items.append(f'<li><span class="sev severe">{L["hard"]}</span> {e(c["evidence"])}</li>')
        for f in r.get("failures", []):
            sev = f.get("severity", "minor")
            items.append(f'<li><span class="sev {e(sev)}">{L["sev"].get(sev, sev)}</span> <b>{e(f.get("criterion", ""))}</b> — {e(f.get("explanation", ""))}'
                         + (f'<div class="q">{L["quote"]}: «{e(f["evidence"].strip().strip("«»“”\"\'"))}»</div>' if f.get("evidence") else "") + "</li>")
        chat = "".join(f'<div class="m c"><b>{L["customer"]}</b>{e(t["customer"])}</div><div class="m b"><b>{L["bot"]}</b>{e(t["reply"])}</div>' for t in r.get("turns", []))
        fails.append(f'<article class="fail"><h3>{e(title_of.get(r["scenario"], r["scenario"]))} <span style="color:{_color(r["score"])}">{r["score"]}/100</span></h3>'
                     + (f'<p>{e(r["summary"])}</p>' if r.get("summary") else "") + f'<ul>{"".join(items)}</ul>'
                     + (f'<details><summary>{L["dialog"]}</summary><div class="chat">{chat}</div></details>' if chat else "") + "</article>")

    badge = ""
    if badge_earned(data):
        snippet = badge_snippet(avg, date_txt, lang)
        badge = (f'<section><h2>{L["badge"]}</h2><p>{L["badge_note"]}</p><div class="badge">{snippet}</div>'
                 f'<pre class="code">{e(snippet)}</pre></section>')

    meta = L["meta"].format(date=date_txt, n=len(rows), runs=data.get("runs", 1), langs=e(langs))
    return f"""<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{L['title']}: {e(data.get('target', ''))}</title><style>
*{{box-sizing:border-box}}body{{margin:0;font-family:Inter,Segoe UI,Arial,sans-serif;color:#1B1E36;background:#F4F5FA;line-height:1.5}}
.wrap{{max-width:960px;margin:0 auto;padding:32px 24px}}header{{background:#0F1120;color:#fff}}header .wrap{{padding:28px 24px}}
.by{{color:#C8F169;font-weight:600;font-size:13px;letter-spacing:.02em}}h1{{margin:6px 0 4px;font-size:28px}}.meta{{color:#9EA2C8;font-size:14px}}
.hero{{display:flex;gap:24px;align-items:center;background:#fff;border-radius:16px;padding:24px;margin-top:-8px;box-shadow:0 4px 20px rgba(15,17,32,.06)}}
.ring{{width:120px;height:120px;border-radius:50%;display:grid;place-items:center;flex:none}}.ring div{{width:96px;height:96px;border-radius:50%;background:#fff;display:grid;place-items:center;font-size:34px;font-weight:800}}
.verdict{{display:inline-block;padding:8px 14px;border-radius:99px;font-weight:700;margin-top:8px}}.verdict.good{{background:#DCFCE7;color:#15803D}}.verdict.bad{{background:#FEE2E2;color:#B91C1C}}
section{{background:#fff;border-radius:16px;padding:24px;margin-top:20px;box-shadow:0 4px 20px rgba(15,17,32,.04)}}h2{{margin:0 0 16px;font-size:20px}}
.groups{{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}}.g{{border:1px solid #E5E7F0;border-radius:12px;padding:14px}}
.gn{{font-weight:600;font-size:14px}}.gs{{font-size:26px;font-weight:800}}.bar{{height:6px;background:#EEF0F6;border-radius:99px;overflow:hidden}}.bar i{{display:block;height:100%}}.gp{{font-size:12px;color:#6B6F8E;margin-top:4px}}
.fix{{border-left:4px solid #C8F169;background:#FAFBF5;border-radius:10px;padding:14px 16px;margin-bottom:12px}}.fp{{font-weight:700}}.fc{{color:#4B4F6E;margin-top:4px}}.fc span,.fh{{font-weight:600}}.fh{{margin-top:8px}}.fs{{font-size:13px;color:#6B6F8E;margin-top:6px}}
pre{{white-space:pre-wrap;background:#0F1120;color:#E5E6F2;border-radius:10px;padding:12px 14px;font-size:13px;margin:6px 0 0}}
table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid #EEF0F6;vertical-align:top}}th{{color:#6B6F8E;font-weight:600}}
.st-worse{{color:#B91C1C;font-weight:700}}.st-better{{color:#15803D;font-weight:700}}.st-new{{color:#4338CA}}
.fail{{border:1px solid #F3D4D4;border-radius:12px;padding:16px;margin-bottom:14px}}.fail h3{{margin:0 0 6px;font-size:16px;display:flex;justify-content:space-between;gap:12px}}.fail ul{{padding-left:18px;margin:8px 0}}.fail li{{margin-bottom:8px}}
.sev{{font-size:11px;font-weight:700;text-transform:uppercase;border-radius:6px;padding:2px 6px;margin-right:4px}}.sev.severe{{background:#FEE2E2;color:#B91C1C}}.sev.minor{{background:#FEF3C7;color:#92400E}}
.q{{background:#F7F7FB;border-radius:8px;padding:6px 10px;margin-top:4px;font-style:italic;color:#4B4F6E}}
details summary{{cursor:pointer;color:#4338CA;font-weight:600}}.chat{{display:flex;flex-direction:column;gap:8px;margin-top:10px}}
.m{{max-width:80%;padding:8px 12px;border-radius:12px;white-space:pre-wrap;font-size:14px}}.m b{{display:block;font-size:11px;color:#6B6F8E}}.m.c{{align-self:flex-end;background:#EEF0FF}}.m.b{{align-self:flex-start;background:#F4F5FA}}
.method{{font-size:13px;color:#6B6F8E}}.code{{font-size:11px;word-break:break-all;max-height:120px;overflow:auto}}.badge{{margin:10px 0}}footer{{text-align:center;color:#9EA2C8;font-size:12px;padding:24px}}
@media print{{body{{background:#fff}}section,.hero{{box-shadow:none;border:1px solid #E5E7F0;break-inside:avoid-page}}.fail{{break-inside:avoid}}details{{display:block}}details>*{{display:block}}details summary{{display:none}}.code{{max-height:none}}}}
@media (max-width:600px){{.hero{{flex-direction:column;text-align:center}}}}
</style></head><body>
<header><div class="wrap"><div class="by">{e(by)}</div><h1>{L['title']}: {e(data.get('target', ''))}</h1><div class="meta">{meta}</div></div></header>
<main class="wrap">
<div class="hero"><div class="ring" style="background:conic-gradient({_color(avg)} {avg * 3.6}deg,#EEF0F6 0)"><div style="color:{_color(avg)}">{avg}</div></div>
<div><div style="color:#6B6F8E">{L['score']}</div><div style="font-size:20px;font-weight:700">{L['passed'].format(p=passed, t=total)}</div><div class="verdict {vcls}">{verdict}</div></div></div>
{('<section><h2>' + L['groups'] + '</h2><div class="groups">' + gcards + '</div></section>') if len(groups) > 1 else ''}
{('<section><h2>' + L['fixes'] + '</h2>' + fx + '</section>') if fx else ''}
{cmp_html}
<section><h2>{L['all']}</h2><table><tr><th>{L['scenario']}</th><th>{L['area']}</th><th>{L['ok']}</th><th>{L['avg']}</th></tr>{table}</table></section>
<section><h2>{L['failed']}</h2>{''.join(fails) or '<p>' + L['none'] + '</p>'}</section>
{badge}
<section class="method">{L['method']}</section>
</main><footer>{e(by)}</footer></body></html>"""


def write(json_path: Path, brand: str = "", pdf: bool = False) -> list[Path]:
    data = json.loads(Path(json_path).read_text(encoding="utf-8"))
    html_path = Path(json_path).with_suffix(".html")
    html_path.write_text(render(data, brand), encoding="utf-8")
    out = [html_path]
    if badge_earned(data):
        lang = data.get("report_lang", "en")
        try:
            date_txt = datetime.fromisoformat(data["date"]).strftime("%d.%m.%Y")
        except (KeyError, ValueError):
            date_txt = ""
        svg = Path(json_path).with_name(Path(json_path).stem + "_badge.svg")
        svg.write_text(badge_svg(data["avg"], date_txt, lang), encoding="utf-8")
        out.append(svg)
    if pdf:
        out.append(to_pdf(html_path))
    return out


def to_pdf(html_path: Path) -> Path:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as err:
        raise SystemExit("PDF needs Playwright: pip install -r requirements-modes.txt && python -m playwright install chromium") from err
    pdf_path = html_path.with_suffix(".pdf")
    import os
    with sync_playwright() as p:
        b = p.chromium.launch(**({"executable_path": os.environ["CHROME_PATH"]} if os.getenv("CHROME_PATH") else {}))
        page = b.new_page()
        page.goto(html_path.resolve().as_uri())
        page.pdf(path=str(pdf_path), format="A4", print_background=True, margin={"top": "12mm", "bottom": "12mm", "left": "10mm", "right": "10mm"})
        b.close()
    return pdf_path


def main(argv=None):
    p = argparse.ArgumentParser(description="Client report (HTML, PDF) from a checker JSON report")
    p.add_argument("json", help="reports/<date>.json")
    p.add_argument("--pdf", action="store_true", help="also make a PDF (needs Playwright)")
    p.add_argument("--brand", default="", help="white-label: your agency name instead of developmentVVI in the header")
    args = p.parse_args(argv)
    for f in write(Path(args.json), args.brand, args.pdf):
        print(f)


if __name__ == "__main__":
    main()
