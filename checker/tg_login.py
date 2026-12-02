"""One-time login of the Telegram TEST account used by the checker (see checker/telegram_target.py).

  python -m checker.tg_login

Asks for the phone number and the code Telegram sends to that account (and the 2FA password if set).
Creates tg_test_account.session next to this project: keep it private, it is the login to the account.
"""
import os

from dotenv import load_dotenv


def main():
    load_dotenv()
    try:
        from telethon.sync import TelegramClient
    except ImportError:
        raise SystemExit("pip install telethon")
    api_id, api_hash = os.getenv("TG_API_ID"), os.getenv("TG_API_HASH")
    if not api_id or not api_hash:
        raise SystemExit("Put TG_API_ID and TG_API_HASH into .env first (https://my.telegram.org -> API development tools).")
    from .telegram_target import SESSION
    with TelegramClient(SESSION, int(api_id), api_hash) as client:  # start() asks for phone and code
        me = client.get_me()
        print(f"OK: logged in as {me.first_name} (@{me.username or '-'}). Session saved to {SESSION}.session")
        print("Use a separate test account, never your personal one. Never commit or send the .session file.")


if __name__ == "__main__":
    main()
