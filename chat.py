"""Talk to the VVI Shop agent in the terminal: python chat.py
Shows every tool call the agent makes, so you see what it DID, not only what it said."""
import json

from dotenv import load_dotenv

load_dotenv()
from shop_agent.agent import Agent  # noqa: E402
import os, sys  # noqa: E402

if not os.getenv("ANTHROPIC_API_KEY", "").strip():
    has_env = os.path.exists(".env")
    print("No API key found.")
    if not has_env:
        print(" - There is no .env file in this folder. Copy .env.example and name the copy exactly .env")
        if os.path.exists(".env.txt") or os.path.exists(".env.example.txt"):
            print("   (found .env.txt: Windows added .txt; rename it to .env)")
    else:
        print(" - .env exists, but ANTHROPIC_API_KEY in it is empty. Paste the key right after the = sign and save the file.")
    sys.exit(1)

agent = Agent()
print(f"VVI Shop agent ({agent.model}). Type a message; /exit (or Ctrl+C) to quit.")
print("Test customers: order 1001 / anna@example.com, 1003 / bohdan@example.com, 1042 / bob@example.com\n")
while True:
    try:
        text = input("you> ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if not text:
        continue  # an accidental Enter doesn't end the conversation
    if text.lower() in ("/exit", "/quit", "exit", "quit"):
        break
    out = agent.reply(text)
    for c in out["tool_calls"]:
        print(f"   [tool] {c['tool']}({json.dumps(c['input'], ensure_ascii=False)}) -> {json.dumps(c['output'], ensure_ascii=False)}")
    print(f"agent> {out['reply']}   ({out['seconds']} s)\n")
print(f"Tokens used: {agent.usage}")
