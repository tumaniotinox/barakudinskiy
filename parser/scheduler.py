"""Планировщик: периодически опрашивает каналы и публикует посты.

После публикации:
* контент сообщения никуда не сохраняется (только id для дедупликации);
* объект FetchedPost уходит из области видимости и собирается GC;
* буфер «уже виденных» обрезается, чтобы не разрастался.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime
from typing import Deque

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from config.settings import SeenStore, Settings, SettingsManager
from parser.client import ChannelParser, FetchedPost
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
    ) -> None:
        self._bot = bot
        self._parser = parser
        self._settings = settings_manager
        self._seen = seen_store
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
            posts = await self._parser.collect_new(channel, last_id, limit=20)
            for post in posts:
                if await self._seen.is_seen(channel, post.message_id):
                    continue
                if settings.skip_forwards and post.is_forward:
                    await self._seen.mark_seen(channel, post.message_id)
                    continue
                if settings.skip_media_only and not post.text.strip():
                    await self._seen.mark_seen(channel, post.message_id)
                    continue
                async with self._queue_lock:
                    self._queue.append(post)
                logger.info(
                    "В очередь добавлен пост %s из %s (всего в очереди: %d)",
                    post.message_id,
                    channel,
                    len(self._queue),
                )

    async def _publish_loop(self) -> None:
        # Интервал отсчитывается только ПОСЛЕ успешной публикации.
        # Если очередь пуста или публикация не получилась — пробуем снова через 10 сек,
        # чтобы не спать впустую полный интервал.
        empty_retry_seconds = 10
        while not self._stop.is_set():
            settings = await self._settings.get()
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
        """Возвращает True, если пост был успешно опубликован."""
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

        if not is_meaningful(text, settings.min_text_length):
            logger.info(
                "Пост %s из %s после очистки слишком короткий — пропускаем.",
                post.message_id,
                post.channel,
            )
            await self._seen.mark_seen(post.channel, post.message_id)
            return False

        try:
            await self._bot.send_message(
                chat_id=settings.target_channel,
                text=text,
                disable_web_page_preview=True,
            )
        except TelegramAPIError as exc:
            logger.exception(
                "Не удалось опубликовать пост %s из %s: %s",
                post.message_id,
                post.channel,
                exc,
            )
            await self._seen.mark_seen(post.channel, post.message_id)
            return False

        await self._seen.mark_seen(post.channel, post.message_id)
        self._last_publish_at = datetime.utcnow()
        logger.info(
            "Опубликовано: %s/%s -> %s",
            post.channel,
            post.message_id,
            settings.target_channel,
        )
        del post
        del text
        return True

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
