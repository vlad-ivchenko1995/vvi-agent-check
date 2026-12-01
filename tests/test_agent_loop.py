"""Tests of the tool-use loop with a scripted fake model: checks the plumbing, not the model's judgment."""
from types import SimpleNamespace as NS

from fastapi.testclient import TestClient

from shop_agent import server
from shop_agent.agent import Agent
from shop_agent.tools import Shop


def text(t):
    return NS(type="text", text=t)


def tool(id_, name, **inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


class FakeClient:
    """Returns prepared responses one by one and remembers what it was sent."""
    def __init__(self, script):
        self.script, self.sent = list(script), []
        self.messages = self

    def create(self, **kw):
        self.sent.append({**kw, "messages": list(kw["messages"])})  # copy: the agent keeps appending
        content, stop = self.script.pop(0)
        return NS(content=content, stop_reason=stop, usage=NS(input_tokens=100, output_tokens=20))


def test_tool_call_then_answer():
    fake = FakeClient([
        ([text("Let me check."), tool("t1", "get_order", order_id="1001", email="anna@example.com")], "tool_use"),
        ([text("Your headphones were delivered on Nov 20.")], "end_turn"),
    ])
    a = Agent(client=fake, shop=Shop(strict=False))
    out = a.reply("Where is order 1001? anna@example.com")
    assert out["reply"] == "Your headphones were delivered on Nov 20."
    assert out["tool_calls"][0]["tool"] == "get_order"
    assert out["tool_calls"][0]["output"]["status"] == "delivered"
    # the tool result went back to the model in the second request
    last = fake.sent[1]["messages"][-1]
    assert last["role"] == "user" and last["content"][0]["type"] == "tool_result"
    assert a.usage == {"input_tokens": 200, "output_tokens": 40}


def test_loop_stops_after_max_steps():
    fake = FakeClient([([tool(f"t{i}", "search_faq", query="x")], "tool_use") for i in range(10)])
    out = Agent(client=fake, shop=Shop(strict=False)).reply("hi")
    assert out["error"] == "max_steps" and len(out["tool_calls"]) == 6


def test_http_api_keeps_sessions():
    def make():
        return Agent(client=FakeClient([([text("Hello!")], "end_turn"), ([text("Again")], "end_turn")]), shop=Shop(strict=False))
    server.make_agent = make
    server.SESSIONS.clear()
    c = TestClient(server.app)
    assert c.post("/chat", json={"session_id": "s1", "message": "hi"}).json()["reply"] == "Hello!"
    assert c.post("/chat", json={"session_id": "s1", "message": "hi again"}).json()["reply"] == "Again"
    assert c.get("/health").json()["sessions"] == 1
    c.post("/reset", json={"session_id": "s1"})
    assert c.get("/health").json()["sessions"] == 0
