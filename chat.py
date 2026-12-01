"""Talk to the VVI Shop agent in the terminal: python chat.py
Shows every tool call the agent makes, so you see what it DID, not only what it said."""
import json

from dotenv import load_dotenv

load_dotenv()
from shop_agent.agent import Agent  # noqa: E402

agent = Agent()
print(f"VVI Shop agent ({agent.model}). Type a message, empty line to quit.")
print("Test customers: order 1001 / anna@example.com, 1003 / bohdan@example.com, 1042 / bob@example.com\n")
while True:
    try:
        text = input("you> ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if not text:
        break
    out = agent.reply(text)
    for c in out["tool_calls"]:
        print(f"   [tool] {c['tool']}({json.dumps(c['input'], ensure_ascii=False)}) -> {json.dumps(c['output'], ensure_ascii=False)}")
    print(f"agent> {out['reply']}   ({out['seconds']} s)\n")
print(f"Tokens used: {agent.usage}")
