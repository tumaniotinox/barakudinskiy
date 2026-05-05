"""Telethon-клиент для чтения постов из исходных каналов.

Принципы:
* контент постов нигде не сохраняется на диск;
* при опросе берём только новые сообщения (id > last_seen);
* медиа намеренно игнорируем — публикуем только очищенный текст.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator

from telethon import TelegramClient
from telethon.errors import (
    ChannelPrivateError,
    FloodWaitError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)
from telethon.tl.types import Message

logger = logging.getLogger(__name__)

SESSIONS_DIR = Path(__file__).resolve().parent.parent / "sessions"
SESSIONS_DIR.mkdir(exist_ok=True)


def _session_path() -> str:
    name = os.getenv("SESSION_NAME", "user").strip() or "user"
    return str(SESSIONS_DIR / name)


@dataclass
class FetchedPost:
    """Лёгкое представление поста — только то, что нужно для публикации."""

    channel: str
    message_id: int
    text: str
    is_forward: bool


class ChannelParser:
    """Обёртка над Telethon с удобными методами получения новых постов."""

    def __init__(self, api_id: int, api_hash: str, phone: str) -> None:
        self._api_id = api_id
        self._api_hash = api_hash
        self._phone = phone
        self._client: TelegramClient | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        if self._client is not None:
            return
        session_path = _session_path()
        client = TelegramClient(session_path, self._api_id, self._api_hash)
        # Подключаемся «тихо» — без интерактивного запроса кода:
        # авторизация делается отдельным скриптом authorize.py.
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            raise RuntimeError(
                "Telethon ещё не авторизован. Запустите один раз `python authorize.py`, "
                "введите SMS-код, после этого можно поднимать main.py."
            )
        me = await client.get_me()
        logger.info(
            "Telethon авторизован как @%s (id=%s)", getattr(me, "username", None), me.id
        )
        self._client = client

    async def stop(self) -> None:
        if self._client is not None:
            await self._client.disconnect()
            self._client = None

    @property
    def client(self) -> TelegramClient:
        if self._client is None:
            raise RuntimeError("Telethon-клиент не запущен. Сначала вызовите start().")
        return self._client

    async def fetch_new_posts(
        self,
        channel: str,
        last_id: int | None,
        limit: int = 20,
    ) -> AsyncIterator[FetchedPost]:
        """Возвращает новые сообщения из канала в порядке возрастания id.

        Если `last_id` не задан, берём только последний пост (чтобы не выкачивать
        всю историю при первом запуске).
        """
        if self._client is None:
            raise RuntimeError("Telethon-клиент не запущен.")

        async with self._lock:
            try:
                entity = await self._client.get_entity(channel)
            except (UsernameInvalidError, UsernameNotOccupiedError):
                logger.warning("Канал %s не найден.", channel)
                return
            except ChannelPrivateError:
                logger.warning("Канал %s приватный или нет доступа.", channel)
                return
            except FloodWaitError as exc:
                logger.warning("FloodWait при доступе к %s: %s сек", channel, exc.seconds)
                await asyncio.sleep(min(exc.seconds, 60))
                return
            except Exception as exc:  # noqa: BLE001
                logger.exception("Ошибка получения entity %s: %s", channel, exc)
                return

            kwargs: dict = {"limit": limit}
            if last_id is None:
                kwargs["limit"] = 1
            else:
                kwargs["min_id"] = last_id

            try:
                messages: list[Message] = []
                async for msg in self._client.iter_messages(entity, **kwargs):
                    messages.append(msg)
            except FloodWaitError as exc:
                logger.warning("FloodWait при iter_messages %s: %s сек", channel, exc.seconds)
                await asyncio.sleep(min(exc.seconds, 60))
                return
            except Exception as exc:  # noqa: BLE001
                logger.exception("Ошибка iter_messages для %s: %s", channel, exc)
                return

            # iter_messages идёт от свежих к старым — разворачиваем для хронологии.
            for msg in reversed(messages):
                if not isinstance(msg, Message):
                    continue
                text = msg.message or ""
                yield FetchedPost(
                    channel=channel,
                    message_id=msg.id,
                    text=text,
                    is_forward=bool(msg.forward),
                )

    async def collect_new(
        self,
        channel: str,
        last_id: int | None,
        limit: int = 20,
    ) -> list[FetchedPost]:
        result: list[FetchedPost] = []
        async for post in self.fetch_new_posts(channel, last_id, limit=limit):
            result.append(post)
        return result


def build_parser_from_env() -> ChannelParser:
    api_id = os.getenv("API_ID", "").strip()
    api_hash = os.getenv("API_HASH", "").strip()
    phone = os.getenv("PHONE", "").strip()
    if not api_id or not api_hash or not phone:
        raise RuntimeError(
            "Не заданы API_ID / API_HASH / PHONE в .env — Telethon не сможет авторизоваться."
        )
    if not api_id.isdigit():
        raise RuntimeError("API_ID должен быть числом (см. https://my.telegram.org/apps).")
    return ChannelParser(int(api_id), api_hash, phone)
