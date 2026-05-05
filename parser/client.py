"""Telethon-клиент для чтения постов и медиа из исходных каналов.

Принципы:
* контент постов нигде на диск не сохраняется — после публикации память освобождается;
* медиа скачиваются по требованию в RAM (BytesIO) и сразу отдаются для отправки;
* при опросе берём только новые сообщения (id > last_seen);
* для альбомов (group of photos/videos) храним общий `grouped_id` и
  собираем все элементы группы при публикации.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator

from telethon import TelegramClient
from telethon.errors import (
    ChannelPrivateError,
    FloodWaitError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)
from telethon.tl.types import (
    Document,
    DocumentAttributeAnimated,
    DocumentAttributeAudio,
    DocumentAttributeFilename,
    DocumentAttributeVideo,
    Message,
    MessageMediaDocument,
    MessageMediaPhoto,
    Photo,
)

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
    has_media: bool
    grouped_id: int | None = None  # id альбома (если медиа объединены)
    extra_message_ids: list[int] = field(default_factory=list)
    # ^ остальные сообщения альбома (нужны, чтобы пометить их seen и не опубликовать повторно)


@dataclass
class MediaItem:
    """Скачанный кусок медиа в памяти, готовый к отправке через aiogram."""

    data: bytes
    filename: str
    kind: str  # "photo" | "video" | "document" | "audio" | "voice" | "animation"


class ChannelParser:
    """Обёртка над Telethon с удобными методами получения новых постов и медиа."""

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
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            raise RuntimeError(
                "Telethon ещё не авторизован. Запустите один раз `python authorize.py request`, "
                "затем `python authorize.py code <КОД>`."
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
        initial_count: int = 3,
    ) -> AsyncIterator[FetchedPost]:
        """Возвращает новые сообщения из канала в порядке возрастания id.

        Если `last_id` не задан, берём `initial_count` последних постов
        (чтобы при первом запуске не выкачивать всю историю и при этом дать
        пользователю свежую ленту).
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

            kwargs: dict = {}
            if last_id is None:
                kwargs["limit"] = max(1, int(initial_count))
            else:
                kwargs["limit"] = limit
                kwargs["min_id"] = last_id

            try:
                messages: list[Message] = []
                async for msg in self._client.iter_messages(entity, **kwargs):
                    if isinstance(msg, Message):
                        messages.append(msg)
            except FloodWaitError as exc:
                logger.warning("FloodWait при iter_messages %s: %s сек", channel, exc.seconds)
                await asyncio.sleep(min(exc.seconds, 60))
                return
            except Exception as exc:  # noqa: BLE001
                logger.exception("Ошибка iter_messages для %s: %s", channel, exc)
                return

            # iter_messages идёт от свежих к старым — разворачиваем для хронологии.
            messages.sort(key=lambda m: m.id)

            # Группируем альбомы по grouped_id.
            seen_groups: set[int] = set()
            for msg in messages:
                gid = getattr(msg, "grouped_id", None)
                if gid is not None:
                    if gid in seen_groups:
                        continue
                    seen_groups.add(gid)
                    group_msgs = [m for m in messages if getattr(m, "grouped_id", None) == gid]
                    # представителем берём первое сообщение группы с непустым текстом (caption),
                    # а если такого нет — самое раннее.
                    rep = next((m for m in group_msgs if (m.message or "").strip()), group_msgs[0])
                    others = [m.id for m in group_msgs if m.id != rep.id]
                    yield FetchedPost(
                        channel=channel,
                        message_id=rep.id,
                        text=rep.message or "",
                        is_forward=bool(rep.forward),
                        has_media=any(m.media is not None for m in group_msgs),
                        grouped_id=gid,
                        extra_message_ids=others,
                    )
                else:
                    yield FetchedPost(
                        channel=channel,
                        message_id=msg.id,
                        text=msg.message or "",
                        is_forward=bool(msg.forward),
                        has_media=msg.media is not None,
                    )

    async def collect_new(
        self,
        channel: str,
        last_id: int | None,
        limit: int = 20,
        initial_count: int = 3,
    ) -> list[FetchedPost]:
        result: list[FetchedPost] = []
        async for post in self.fetch_new_posts(
            channel, last_id, limit=limit, initial_count=initial_count
        ):
            result.append(post)
        return result

    async def fetch_album(self, channel: str, message_id: int, grouped_id: int) -> list[Message]:
        """Возвращает все сообщения альбома (по grouped_id)."""
        if self._client is None:
            raise RuntimeError("Telethon-клиент не запущен.")
        async with self._lock:
            entity = await self._client.get_entity(channel)
            ids_around = list(range(max(1, message_id - 9), message_id + 10))
            messages: list[Message] = []
            async for m in self._client.iter_messages(entity, ids=ids_around):
                if (
                    isinstance(m, Message)
                    and getattr(m, "grouped_id", None) == grouped_id
                ):
                    messages.append(m)
            messages.sort(key=lambda m: m.id)
            return messages

    async def fetch_message(self, channel: str, message_id: int) -> Message | None:
        if self._client is None:
            raise RuntimeError("Telethon-клиент не запущен.")
        async with self._lock:
            entity = await self._client.get_entity(channel)
            msg = await self._client.get_messages(entity, ids=message_id)
            if isinstance(msg, Message):
                return msg
            return None

    async def download_media(self, msg: Message) -> MediaItem | None:
        """Скачивает медиа сообщения в память (BytesIO)."""
        if self._client is None or msg.media is None:
            return None
        buf = io.BytesIO()
        try:
            await self._client.download_media(msg, file=buf)
        except FloodWaitError as exc:
            logger.warning("FloodWait при скачивании медиа: %s сек", exc.seconds)
            await asyncio.sleep(min(exc.seconds, 60))
            return None
        except Exception as exc:  # noqa: BLE001
            logger.exception("Не удалось скачать медиа: %s", exc)
            return None
        data = buf.getvalue()
        buf.close()
        if not data:
            return None
        kind, filename = _classify_media(msg, len(data))
        return MediaItem(data=data, filename=filename, kind=kind)


def _classify_media(msg: Message, size: int) -> tuple[str, str]:
    """Определяет тип медиа и подходящее имя файла.

    Порядок важен: видео/гифка/аудио должны определяться ДО fallback на «document»,
    иначе видео уйдёт как файл и не будет проигрываться инлайн.
    """
    media = msg.media
    base = f"{msg.id}"

    if isinstance(media, MessageMediaPhoto) or isinstance(getattr(media, "photo", None), Photo):
        return "photo", f"{base}.jpg"

    if isinstance(media, MessageMediaDocument):
        doc = media.document
        if isinstance(doc, Document):
            mime = (doc.mime_type or "").lower()
            attrs = list(doc.attributes or [])

            file_name: str | None = None
            for a in attrs:
                if isinstance(a, DocumentAttributeFilename) and getattr(a, "file_name", None):
                    file_name = a.file_name
                    break
            ext_from_mime = ""
            if "/" in mime:
                ext_from_mime = mime.split("/", 1)[1].split(";", 1)[0].strip()
            ext_from_name = ""
            if file_name and "." in file_name:
                ext_from_name = file_name.rsplit(".", 1)[1].lower()

            audio_attr = next((a for a in attrs if isinstance(a, DocumentAttributeAudio)), None)
            video_attr = next((a for a in attrs if isinstance(a, DocumentAttributeVideo)), None)
            is_animated = any(isinstance(a, DocumentAttributeAnimated) for a in attrs)

            # Voice (голосовое) — самый узкий случай
            if audio_attr is not None and getattr(audio_attr, "voice", False):
                return "voice", file_name or f"{base}.ogg"

            # Animation (gif) — анимированный или mime image/gif
            if is_animated or mime == "image/gif" or ext_from_name == "gif":
                return "animation", file_name or f"{base}.gif"

            # Video — основной случай: есть DocumentAttributeVideo либо mime video/*
            if video_attr is not None or mime.startswith("video/"):
                ext = ext_from_name or ext_from_mime or "mp4"
                return "video", file_name or f"{base}.{ext}"

            # Audio (не голосовое)
            if audio_attr is not None or mime.startswith("audio/"):
                ext = ext_from_name or ext_from_mime or "mp3"
                return "audio", file_name or f"{base}.{ext}"

            # Fallback — обычный документ (zip, pdf и т.п.)
            ext = ext_from_name or ext_from_mime or "bin"
            return "document", file_name or f"{base}.{ext}"

    return "document", f"{base}.bin"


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
