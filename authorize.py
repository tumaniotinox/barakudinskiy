"""Двухшаговая авторизация Telethon.

Шаг 1 — `python authorize.py request`
    Telegram пришлёт код в приложение/SMS, и сохранится `data/auth_state.json`.

Шаг 2 — `python authorize.py code 12345 [--password <2fa>]`
    Завершает вход и создаёт сессию `sessions/<SESSION_NAME>.session`.

После этого можно поднимать `main.py` — он будет стартовать без интерактива.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

ROOT = Path(__file__).resolve().parent
SESSIONS_DIR = ROOT / "sessions"
SESSIONS_DIR.mkdir(exist_ok=True)
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
STATE_FILE = DATA_DIR / "auth_state.json"


def _read_env() -> tuple[int, str, str, str]:
    load_dotenv()
    api_id = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()
    phone = os.getenv("PHONE", "").strip()
    session_name = os.getenv("SESSION_NAME", "user").strip() or "user"
    if not api_id.isdigit():
        raise SystemExit("API_ID должен быть числом (см. https://my.telegram.org/apps).")
    if not api_hash:
        raise SystemExit("API_HASH не задан в .env.")
    if not phone:
        raise SystemExit("PHONE не задан в .env (например +79991234567).")
    return int(api_id), api_hash, phone, session_name


async def cmd_request() -> int:
    api_id, api_hash, phone, session_name = _read_env()
    session_path = SESSIONS_DIR / session_name
    client = TelegramClient(str(session_path), api_id, api_hash)
    await client.connect()
    try:
        if await client.is_user_authorized():
            me = await client.get_me()
            print(f"Уже авторизованы как @{me.username} (id={me.id}). Ничего делать не нужно.")
            return 0
        sent = await client.send_code_request(phone)
        STATE_FILE.write_text(
            json.dumps({"phone": phone, "phone_code_hash": sent.phone_code_hash}),
            encoding="utf-8",
        )
        print(
            "Код подтверждения отправлен в Telegram (приложение/SMS).\n"
            "Когда придёт — пришлите его сюда, или выполните:\n"
            "  python authorize.py code <КОД>\n"
            "Если у аккаунта включён облачный пароль (2FA), добавьте --password <ПАРОЛЬ>."
        )
        return 0
    finally:
        await client.disconnect()


async def cmd_code(code: str, password: str | None) -> int:
    api_id, api_hash, phone, session_name = _read_env()
    if not STATE_FILE.exists():
        print("Нет сохранённого запроса кода. Сначала выполните `python authorize.py request`.")
        return 2
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print("Файл состояния повреждён. Удалите data/auth_state.json и повторите request.")
        return 2
    code_hash = state.get("phone_code_hash")
    saved_phone = state.get("phone") or phone
    if not code_hash:
        print("В файле состояния нет phone_code_hash. Повторите request.")
        return 2

    session_path = SESSIONS_DIR / session_name
    client = TelegramClient(str(session_path), api_id, api_hash)
    await client.connect()
    try:
        try:
            await client.sign_in(phone=saved_phone, code=code, phone_code_hash=code_hash)
        except SessionPasswordNeededError:
            if not password:
                print(
                    "У аккаунта включён облачный пароль (2FA). Запустите так:\n"
                    "  python authorize.py code <КОД> --password <ПАРОЛЬ>"
                )
                return 3
            await client.sign_in(password=password)
        me = await client.get_me()
        print(f"Готово! Авторизованы как @{me.username} (id={me.id}).")
        try:
            STATE_FILE.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
        return 0
    finally:
        await client.disconnect()


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Авторизация Telethon в два шага.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("request", help="Запросить код подтверждения")
    cp = sub.add_parser("code", help="Ввести полученный код")
    cp.add_argument("code", help="Код из Telegram (5–6 цифр)")
    cp.add_argument("--password", help="Облачный пароль 2FA, если включён", default=None)
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    if args.cmd == "request":
        return asyncio.run(cmd_request())
    if args.cmd == "code":
        return asyncio.run(cmd_code(args.code, args.password))
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(1)
