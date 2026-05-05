"""Управление настройками бота.

Хранит ТОЛЬКО конфигурацию и идентификаторы уже опубликованных постов
(чтобы не публиковать дубли). Сам контент постов нигде не сохраняется —
прочитали из канала, очистили, опубликовали и забыли.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import aiofiles
from dotenv import load_dotenv

load_dotenv()

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)

SETTINGS_FILE = DATA_DIR / "settings.json"
SEEN_FILE = DATA_DIR / "seen.json"
HASHES_FILE = DATA_DIR / "content_hashes.json"

# Максимум хранимых id «уже виденных» сообщений на канал.
# Это лишь короткий буфер для дедупликации — содержимое постов не сохраняется.
MAX_SEEN_PER_CHANNEL = 200
MAX_CONTENT_HASHES = 500


@dataclass
class Settings:
    """Изменяемые из бота параметры."""

    enabled: bool = True
    realtime_mode: bool = False          # если True — публиковать сразу, как только нашли пост
    interval_minutes: int = 30           # период публикации очередного поста (если realtime=False)
    check_interval_seconds: int = 120    # как часто опрашивать каналы
    min_text_length: int = 0             # минимальная длина текста (0 — не фильтровать, важно для альбомов)
    max_text_length: int = 4000          # обрезка слишком длинных подписей
    include_media: bool = True           # публиковать медиа (фото/видео/документы/альбомы)
    skip_media_only: bool = False        # если True — пропускать посты без текста (только-медиа)
    skip_forwards: bool = False          # пропускать пересылки
    initial_posts_count: int = 3         # сколько последних постов брать при первом старте на канал
    dedupe_by_content: bool = True       # не публиковать повторно один и тот же текст с разных каналов
    quiet_hours: list[int] = field(default_factory=list)  # часы, в которые не публиковать (0..23)
    source_channels: list[str] = field(default_factory=list)
    target_channel: str = ""
    admin_ids: list[int] = field(default_factory=list)
    custom_footer: str = ""              # необязательный текст-подпись после поста
    remove_links: bool = True
    remove_mentions: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


class SettingsManager:
    """Асинхронный менеджер настроек с защитой от гонок."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._settings = Settings()
        self._loaded = False

    async def load(self) -> Settings:
        async with self._lock:
            if SETTINGS_FILE.exists():
                async with aiofiles.open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    raw = await f.read()
                try:
                    data = json.loads(raw) if raw.strip() else {}
                except json.JSONDecodeError:
                    data = {}
                self._settings = Settings.from_dict(data)
            else:
                self._settings = Settings()

            # Дополняем из переменных окружения, если их ещё нет в файле.
            self._apply_env_defaults()
            self._loaded = True
            await self._save_unlocked()
            return self._settings

    def _apply_env_defaults(self) -> None:
        target = os.getenv("TARGET_CHANNEL", "").strip()
        if target and not self._settings.target_channel:
            self._settings.target_channel = target

        admin_env = os.getenv("ADMIN_IDS", "").strip()
        if admin_env and not self._settings.admin_ids:
            ids: list[int] = []
            for part in admin_env.split(","):
                part = part.strip()
                if part.lstrip("-").isdigit():
                    ids.append(int(part))
            self._settings.admin_ids = ids

    async def get(self) -> Settings:
        if not self._loaded:
            await self.load()
        return self._settings

    async def update(self, **kwargs: Any) -> Settings:
        async with self._lock:
            for key, value in kwargs.items():
                if hasattr(self._settings, key):
                    setattr(self._settings, key, value)
            await self._save_unlocked()
            return self._settings

    async def _save_unlocked(self) -> None:
        data = json.dumps(self._settings.to_dict(), ensure_ascii=False, indent=2)
        async with aiofiles.open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            await f.write(data)


class SeenStore:
    """Минимальный набор id уже опубликованных сообщений (по каналам).

    Хранит ТОЛЬКО id (не контент) и обрезает буфер по `MAX_SEEN_PER_CHANNEL`,
    чтобы файл не разрастался.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._data: dict[str, list[int]] = {}
        self._loaded = False

    async def load(self) -> None:
        async with self._lock:
            if SEEN_FILE.exists():
                async with aiofiles.open(SEEN_FILE, "r", encoding="utf-8") as f:
                    raw = await f.read()
                try:
                    data = json.loads(raw) if raw.strip() else {}
                except json.JSONDecodeError:
                    data = {}
                if isinstance(data, dict):
                    self._data = {
                        str(k): list({int(x) for x in v if isinstance(x, int)})
                        for k, v in data.items()
                        if isinstance(v, list)
                    }
            self._loaded = True

    async def is_seen(self, channel: str, message_id: int) -> bool:
        if not self._loaded:
            await self.load()
        return message_id in self._data.get(channel, [])

    async def mark_seen(self, channel: str, message_id: int) -> None:
        if not self._loaded:
            await self.load()
        async with self._lock:
            ids = self._data.setdefault(channel, [])
            if message_id in ids:
                return
            ids.append(message_id)
            if len(ids) > MAX_SEEN_PER_CHANNEL:
                # Оставляем только последние MAX_SEEN_PER_CHANNEL — это память не забивает.
                self._data[channel] = ids[-MAX_SEEN_PER_CHANNEL:]
            await self._save_unlocked()

    async def get_last_id(self, channel: str) -> int | None:
        if not self._loaded:
            await self.load()
        ids = self._data.get(channel, [])
        return max(ids) if ids else None

    async def _save_unlocked(self) -> None:
        data = json.dumps(self._data, ensure_ascii=False)
        async with aiofiles.open(SEEN_FILE, "w", encoding="utf-8") as f:
            await f.write(data)


class ContentHashStore:
    """Маленький LRU-буфер хешей опубликованного текста.

    Нужен только для того, чтобы не публиковать один и тот же материал, который
    одновременно вышел в разных исходных каналах. Сами тексты не сохраняются —
    только их короткие SHA1-хеши.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._order: list[str] = []
        self._set: set[str] = set()
        self._loaded = False

    async def load(self) -> None:
        async with self._lock:
            if HASHES_FILE.exists():
                async with aiofiles.open(HASHES_FILE, "r", encoding="utf-8") as f:
                    raw = await f.read()
                try:
                    data = json.loads(raw) if raw.strip() else []
                except json.JSONDecodeError:
                    data = []
                if isinstance(data, list):
                    self._order = [str(x) for x in data][-MAX_CONTENT_HASHES:]
                    self._set = set(self._order)
            self._loaded = True

    async def has(self, content_hash: str) -> bool:
        if not self._loaded:
            await self.load()
        return content_hash in self._set

    async def add(self, content_hash: str) -> None:
        if not self._loaded:
            await self.load()
        async with self._lock:
            if content_hash in self._set:
                return
            self._order.append(content_hash)
            self._set.add(content_hash)
            if len(self._order) > MAX_CONTENT_HASHES:
                drop = self._order[: len(self._order) - MAX_CONTENT_HASHES]
                self._order = self._order[-MAX_CONTENT_HASHES:]
                for h in drop:
                    self._set.discard(h)
            await self._save_unlocked()

    async def _save_unlocked(self) -> None:
        data = json.dumps(self._order, ensure_ascii=False)
        async with aiofiles.open(HASHES_FILE, "w", encoding="utf-8") as f:
            await f.write(data)


settings_manager = SettingsManager()
seen_store = SeenStore()
content_hashes = ContentHashStore()
