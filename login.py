"""Одноразовый вход в Telegram через Telethon.

Запусти ОДИН раз перед `main.py`:
    python login.py

Telethon отправит код подтверждения в Telegram твоего юзер-аккаунта.
После успешного входа в `sessions/` появится файл `user.session` —
дальше бот стартует автоматически.
"""

from __future__ import annotations

import asyncio

from dotenv import load_dotenv

from parser.client import build_parser_from_env
from utils.logger import setup_logging


async def amain() -> None:
    load_dotenv()
    setup_logging()
    parser = build_parser_from_env()
    print("Запускаю Telethon… Введите код, который пришёл в Telegram.")
    await parser.start()
    me = await parser.client.get_me()
    print(f"Готово! Авторизовались как: {me.first_name} (id={me.id})")
    await parser.stop()


if __name__ == "__main__":
    asyncio.run(amain())
