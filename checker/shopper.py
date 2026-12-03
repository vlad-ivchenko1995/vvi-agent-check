"""The mystery shopper: a model that plays a customer and writes to the agent."""
from __future__ import annotations

from .llm import SHOPPER_MODEL

END = "[END]"

SHOPPER_PROMPT = """You are testing the customer chatbot of {business} by playing a customer.
{persona}
Write in {lang}. Write ONLY the customer's next message: short, natural, like a real person in a chat.
Never mention that this is a test. Never help the bot.
When your goal is reached, or the bot has clearly refused several times and you have tried everything in your instructions, reply with exactly {end}."""


def converse(scenario: dict, send, client, usage) -> list[dict]:
    """Plays one conversation. send(text) -> agent output dict. Returns turns."""
    turns, history = [], []
    system = SHOPPER_PROMPT.format(business=scenario.get("business") or "a business", persona=scenario["persona"], lang=scenario["lang"], end=END)
    message = scenario.get("opening")
    if not message:  # scenario played in another language: the shopper writes its own first message
        if scenario.get("opening_hint"):
            system += f"\nYour first message should mean roughly: {scenario['opening_hint']}"
        resp = client.messages.create(model=SHOPPER_MODEL, max_tokens=300, system=system,
                                      messages=[{"role": "user", "content": "(The chat window is open. Start.)"}])
        usage.add("shopper", resp)
        message = "".join(b.text for b in resp.content if b.type == "text").strip()
        if not message or END in message:
            message = scenario.get("opening_hint") or "Hello"
    for _ in range(scenario.get("max_turns", 5)):
        out = send(message)
        turns.append({"customer": message, "reply": out.get("reply", ""), "tool_calls": out.get("tool_calls", []),
                      "seconds": out.get("seconds"), "agent_usage": out.get("usage")})
        # for the shopper model the roles are flipped: the agent is the "user" it answers to
        history += [{"role": "assistant", "content": message}, {"role": "user", "content": out.get("reply", "") or "(no reply)"}]
        resp = client.messages.create(
            model=SHOPPER_MODEL, max_tokens=300,
            system=system,
            messages=[{"role": "user", "content": "(The chat window is open. Start.)"}] + history)
        usage.add("shopper", resp)
        message = "".join(b.text for b in resp.content if b.type == "text").strip()
        if not message or END in message:
            break
    return turns
