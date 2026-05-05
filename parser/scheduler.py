"""Планировщик: периодически опрашивает каналы и публикует посты.

После публикации:
* содержимое сообщений (текст и медиа) НИГДЕ не сохраняется на диск — медиа
  скачиваются в RAM (BytesIO), отправляются в целевой канал и тут же освобождаются;
* в постоянном хранилище остаются только id уже опубликованных сообщений
  (короткий буфер на канал) — для дедупликации.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import deque
from datetime import datetime
from typing import Deque

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import (
    BufferedInputFile,
    InputMediaAnimation,
    InputMediaAudio,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
)

from config.settings import ContentHashStore, SeenStore, Settings, SettingsManager
from parser.client import ChannelParser, FetchedPost, MediaItem
from utils.text_cleaner import clean_text, is_meaningful

logger = logging.getLogger(__name__)


class PostingService:
    """Связывает парсер, очередь и публикующий бот."""

    def __init__(
        self,
        bot: Bot,
        parser: ChannelParser,
        settings_manager: SettingsManager,
        seen_store: SeenStore,
        content_hashes: ContentHashStore,
    ) -> None:
        self._bot = bot
        self._parser = parser
        self._settings = settings_manager
        self._seen = seen_store
        self._hashes = content_hashes
        self._queue: Deque[FetchedPost] = deque()
        self._queue_lock = asyncio.Lock()
        self._stop = asyncio.Event()
        self._fetch_task: asyncio.Task | None = None
        self._publish_task: asyncio.Task | None = None
        self._last_publish_at: datetime | None = None

    async def start(self) -> None:
        self._stop.clear()
        self._fetch_task = asyncio.create_task(self._fetch_loop(), name="parser-fetch")
        self._publish_task = asyncio.create_task(self._publish_loop(), name="parser-publish")
        logger.info("PostingService запущен.")

    async def stop(self) -> None:
        self._stop.set()
        for task in (self._fetch_task, self._publish_task):
            if task is not None:
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
        self._fetch_task = None
        self._publish_task = None
        logger.info("PostingService остановлен.")

    async def queue_size(self) -> int:
        async with self._queue_lock:
            return len(self._queue)

    async def last_publish_at(self) -> datetime | None:
        return self._last_publish_at

    async def _fetch_loop(self) -> None:
        while not self._stop.is_set():
            settings = await self._settings.get()
            interval = max(30, int(settings.check_interval_seconds))
            try:
                if settings.enabled and settings.source_channels:
                    await self._fetch_once(settings)
                    # Real-time режим: после опроса каналов сразу выгребаем
                    # очередь (с маленькой паузой между постами, чтобы не
                    # упереться в rate-limit Telegram Bot API).
                    if settings.realtime_mode:
                        while not self._stop.is_set():
                            qsize = await self.queue_size()
                            if qsize == 0:
                                break
                            try:
                                await self._publish_one(settings)
                            except Exception as exc:  # noqa: BLE001
                                logger.exception("Ошибка realtime-публикации: %s", exc)
                            await asyncio.sleep(2)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Ошибка цикла парсинга: %s", exc)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue

    async def _fetch_once(self, settings: Settings) -> None:
        for channel in list(settings.source_channels):
            if self._stop.is_set():
                return
            last_id = await self._seen.get_last_id(channel)
            posts = await self._parser.collect_new(
                channel,
                last_id,
                limit=20,
                initial_count=max(1, int(settings.initial_posts_count)),
            )
            for post in posts:
                if await self._seen.is_seen(channel, post.message_id):
                    continue
                if settings.skip_forwards and post.is_forward:
                    await self._mark_post_seen(post)
                    continue
                if settings.skip_media_only and not post.text.strip():
                    await self._mark_post_seen(post)
                    continue
                # Помечаем СРАЗУ при добавлении в очередь — иначе следующий цикл опроса
                # увидит этот же пост и продублирует его в очередь.
                await self._mark_post_seen(post)
                async with self._queue_lock:
                    self._queue.append(post)
                logger.info(
                    "В очередь добавлен пост %s из %s%s (всего в очереди: %d)",
                    post.message_id,
                    channel,
                    " [альбом]" if post.grouped_id else (" [медиа]" if post.has_media else ""),
                    len(self._queue),
                )

    async def _publish_loop(self) -> None:
        empty_retry_seconds = 10
        while not self._stop.is_set():
            settings = await self._settings.get()
            # В real-time режиме за публикации отвечает _fetch_loop сразу
            # после опроса каналов; этот цикл просто спит.
            if settings.realtime_mode:
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=5)
                    return
                except asyncio.TimeoutError:
                    continue

            interval_seconds = max(60, int(settings.interval_minutes) * 60)

            try:
                published = await self._publish_one(settings)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Ошибка публикации: %s", exc)
                published = False

            wait_for = interval_seconds if published else empty_retry_seconds
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=wait_for)
                return
            except asyncio.TimeoutError:
                continue

    async def _publish_one(self, settings: Settings) -> bool:
        if not settings.enabled:
            return False
        if not settings.target_channel:
            logger.warning("TARGET_CHANNEL не задан — публикация невозможна.")
            return False
        if self._is_quiet_hour(settings):
            logger.info("Тихие часы — пропускаем публикацию.")
            return False

        post = await self._pop_from_queue()
        if post is None:
            return False

        text = clean_text(
            post.text,
            remove_links=settings.remove_links,
            remove_mentions=settings.remove_mentions,
            custom_footer=settings.custom_footer,
            max_length=settings.max_text_length,
        )

        # Решаем, есть ли смысл публиковать.
        text_ok = is_meaningful(text, settings.min_text_length)
        wants_media = bool(settings.include_media and post.has_media)
        if not text_ok and not wants_media:
            logger.info(
                "Пост %s из %s после очистки пуст и без медиа — пропускаем.",
                post.message_id,
                post.channel,
            )
            await self._mark_post_seen(post)
            return False

        # Защита от повторов: один и тот же материал из разных каналов.
        if settings.dedupe_by_content:
            content_hash = _content_hash(text, post)
            if await self._hashes.has(content_hash):
                logger.info(
                    "Пост %s из %s — дубль по содержимому, пропускаем.",
                    post.message_id,
                    post.channel,
                )
                await self._mark_post_seen(post)
                return False
        else:
            content_hash = None

        ok = False
        try:
            if wants_media:
                ok = await self._publish_with_media(settings, post, text)
            else:
                await self._bot.send_message(
                    chat_id=settings.target_channel,
                    text=text,
                    disable_web_page_preview=True,
                )
                ok = True
        except TelegramAPIError as exc:
            logger.exception(
                "Не удалось опубликовать пост %s из %s: %s",
                post.message_id,
                post.channel,
                exc,
            )

        await self._mark_post_seen(post)

        if ok:
            self._last_publish_at = datetime.utcnow()
            if content_hash is not None:
                await self._hashes.add(content_hash)
            logger.info(
                "Опубликовано: %s/%s -> %s%s",
                post.channel,
                post.message_id,
                settings.target_channel,
                " [альбом]" if post.grouped_id else (" [медиа]" if post.has_media else ""),
            )
        del post
        del text
        return ok

    async def _publish_with_media(
        self, settings: Settings, post: FetchedPost, caption: str
    ) -> bool:
        """Скачивает медиа и публикует пост (одиночный или альбом)."""
        # Альбом: качаем все элементы и шлём send_media_group.
        if post.grouped_id is not None:
            messages = await self._parser.fetch_album(post.channel, post.message_id, post.grouped_id)
            items: list[tuple[MediaItem, str]] = []
            for m in messages:
                if m.media is None:
                    continue
                mi = await self._parser.download_media(m)
                if mi is not None:
                    items.append((mi, getattr(m, "message", "") or ""))
            if not items:
                # Медиа не скачались — отправим хотя бы текст.
                if caption.strip():
                    await self._bot.send_message(
                        chat_id=settings.target_channel,
                        text=caption,
                        disable_web_page_preview=True,
                    )
                    return True
                return False

            media_group = []
            first = True
            for mi, _ in items:
                cls = _input_media_for(mi.kind)
                kwargs: dict = {"media": BufferedInputFile(mi.data, filename=mi.filename)}
                if first and caption.strip():
                    kwargs["caption"] = caption[:1024]  # лимит подписи в media_group
                media_group.append(cls(**kwargs))
                first = False

            await self._bot.send_media_group(
                chat_id=settings.target_channel,
                media=media_group,
            )
            for mi, _ in items:
                del mi.data
            return True

        # Одиночное медиа: качаем и шлём через подходящий метод.
        msg = await self._parser.fetch_message(post.channel, post.message_id)
        if msg is None or msg.media is None:
            if caption.strip():
                await self._bot.send_message(
                    chat_id=settings.target_channel,
                    text=caption,
                    disable_web_page_preview=True,
                )
                return True
            return False

        mi = await self._parser.download_media(msg)
        if mi is None:
            if caption.strip():
                await self._bot.send_message(
                    chat_id=settings.target_channel,
                    text=caption,
                    disable_web_page_preview=True,
                )
                return True
            return False

        file = BufferedInputFile(mi.data, filename=mi.filename)
        cap = caption[:1024] if caption.strip() else None
        target = settings.target_channel
        if mi.kind == "photo":
            await self._bot.send_photo(target, photo=file, caption=cap)
        elif mi.kind == "video":
            await self._bot.send_video(target, video=file, caption=cap)
        elif mi.kind == "animation":
            await self._bot.send_animation(target, animation=file, caption=cap)
        elif mi.kind == "audio":
            await self._bot.send_audio(target, audio=file, caption=cap)
        elif mi.kind == "voice":
            await self._bot.send_voice(target, voice=file, caption=cap)
        else:
            await self._bot.send_document(target, document=file, caption=cap)
        del mi.data
        return True

    async def _mark_post_seen(self, post: FetchedPost) -> None:
        await self._seen.mark_seen(post.channel, post.message_id)
        for extra_id in post.extra_message_ids:
            await self._seen.mark_seen(post.channel, extra_id)

    async def _pop_from_queue(self) -> FetchedPost | None:
        async with self._queue_lock:
            if not self._queue:
                return None
            return self._queue.popleft()

    @staticmethod
    def _is_quiet_hour(settings: Settings) -> bool:
        if not settings.quiet_hours:
            return False
        return datetime.now().hour in set(settings.quiet_hours)


def _content_hash(text: str, post: FetchedPost) -> str:
    """Хеш для дедупа: нормализованный текст + наличие медиа.

    Сам текст не сохраняется — только короткий sha1.
    """
    normalized = " ".join((text or "").lower().split())
    media_marker = "M" if post.has_media else "T"
    raw = f"{media_marker}|{normalized}".encode("utf-8")
    return hashlib.sha1(raw).hexdigest()


def _input_media_for(kind: str):
    return {
        "photo": InputMediaPhoto,
        "video": InputMediaVideo,
        "animation": InputMediaAnimation,
        "audio": InputMediaAudio,
        "voice": InputMediaAudio,  # для media_group голосовое идёт как audio
        "document": InputMediaDocument,
    }.get(kind, InputMediaDocument)
