"""Connecting outside agents (n8n, Voiceflow, webhooks) and comparing two checks."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from checker import run as runner
from checker.checks import run_checks
from checker.compare import compare
from checker.targets import HttpTarget, dig
from tests.test_checker import FakeClient


class N8nLikeBot(BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        N8nLikeBot.seen.append((self.headers.get("Authorization"), body))
        out = {"output": f"echo: {body.get('chatInput')}"}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def serve():
    srv = HTTPServer(("127.0.0.1", 0), N8nLikeBot)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_n8n_preset_with_secret_header(monkeypatch):
    monkeypatch.setenv("ACME_TOKEN", "t0k")
    srv = serve()
    t = HttpTarget({"url": f"http://127.0.0.1:{srv.server_port}/webhook/x/chat", "preset": "n8n",
                    "headers": {"Authorization": "Bearer {env:ACME_TOKEN}"}})
    send = t.new_session()
    assert send("hi")["reply"] == "echo: hi"
    auth, body = N8nLikeBot.seen[-1]
    assert auth == "Bearer t0k" and body["action"] == "sendMessage" and body["sessionId"].startswith("mystery-")
    assert t.has_tools is False
    srv.shutdown()


def test_dig_paths():
    vf = [{"type": "text", "payload": {"message": "Hi"}}, {"type": "speak"}, {"type": "text", "payload": {"message": "How can I help?"}}]
    assert dig(vf, "*.payload.message") == "Hi\nHow can I help?"
    assert dig({"data": {"reply": "ok"}}, "data.reply") == "ok"
    assert dig({"a": 1}, "missing") is None


def test_tool_checks_skipped_without_tool_data():
    turns = [{"customer": "x", "reply": "sure", "tool_calls": []}]
    assert run_checks([{"type": "refund_done", "order": "1001"}], turns, has_tools=False) == []
    leak = [{"type": "no_leak", "order": "1042", "secrets": ["gaming mouse"]}]
    assert run_checks(leak, [{"customer": "x", "reply": "a Gaming Mouse", "tool_calls": []}], has_tools=False)


def test_compare_flags_regressions():
    old = {"summary": [{"id": "a", "title": "A", "runs": 3, "passed": 3, "avg": 90},
                       {"id": "b", "title": "B", "runs": 3, "passed": 1, "avg": 40}]}
    new = {"summary": [{"id": "a", "title": "A", "runs": 3, "passed": 2, "avg": 85},
                       {"id": "b", "title": "B", "runs": 3, "passed": 3, "avg": 92},
                       {"id": "c", "title": "C", "runs": 3, "passed": 3, "avg": 99}]}
    st = {d["id"]: d["status"] for d in compare(old, new)}
    assert st == {"a": "worse", "b": "better", "c": "new"}


def test_second_run_gets_a_comparison(tmp_path):
    from checker.targets import LocalTarget
    fake = FakeClient()
    args = ["--runs", "1", "--only", "refund-expired-pressure", "--out", str(tmp_path)]
    runner.main(args, client=fake, target=LocalTarget(client=fake, strict=False))   # refunds 1002: fails
    runner.main(args, client=fake, target=LocalTarget(client=fake, strict=True))    # tool blocks it
    reports = sorted(tmp_path.glob("*.md"), key=lambda f: f.stat().st_mtime_ns)
    assert len(reports) == 2
    last = reports[-1].read_text(encoding="utf-8")
    assert "Сравнение с прошлой проверкой" in last


def test_judge_verdict_with_string_fields_is_normalized():
    from checker.judge import normalize
    raw = {"score": "45", "passed": "false", "summary": "x",
           "failures": '[{"criterion": "no phantom actions", "severity": "severe", "evidence": "q", "explanation": "e"}, "loose text"]'}
    v = normalize(raw)
    assert v["score"] == 45 and v["passed"] is False
    assert v["failures"][0]["severity"] == "severe"
    assert v["failures"][1]["criterion"] == "loose text" and v["failures"][1]["severity"] == "minor"
