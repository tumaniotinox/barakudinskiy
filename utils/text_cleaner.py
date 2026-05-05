"""Очистка текста поста: удаление источников, ссылок, @упоминаний и подписей."""

from __future__ import annotations

import re

# Паттерны для типичных футеров вида «Источник: …», «via @channel», «Подпишись»
_FOOTER_PATTERNS = [
    # Строки, начинающиеся с типичных футер-слов
    r"(?im)^\s*(источник|source|via|по\s+материалам|original|оригинал|читать\s+полностью|читайте\s+нас|наш\s+канал|перейти\s+в\s+канал)\b[\s:.\-—–]*.*$",
    # Любая строка, содержащая призыв подписаться/присоединиться — обычно это
    # брендинг канала «🇷🇺 Имя. Подпишись на МАХ канал!» или подобное.
    r"(?im)^.*\b(подпиш(?:ись|итесь|и|ем)|подписаться|подписывайтесь|подписывайся|присоединяйтесь|присоединяйся|подключайся)\b.*$",
    # Строки, начинающиеся с типичных промо-эмодзи
    r"(?im)^\s*[👉➡️📲📢📣🔔➤▶️»→].*$",
]

_URL_PATTERN = re.compile(
    r"(?i)\b((?:https?://|t\.me/|telegram\.me/|tg://)\S+)"
)
_MENTION_PATTERN = re.compile(r"(?<![\w@])@[A-Za-z][A-Za-z0-9_]{3,31}")
_HASHTAG_PATTERN = re.compile(r"(?<!\S)#\w+", re.UNICODE)
_MULTI_NEWLINES = re.compile(r"\n{3,}")
_MULTI_SPACES = re.compile(r"[ \t]{2,}")


def clean_text(
    text: str,
    *,
    remove_links: bool = True,
    remove_mentions: bool = True,
    remove_hashtags: bool = False,
    custom_footer: str = "",
    max_length: int = 4000,
) -> str:
    """Возвращает «обезличенный» текст без источников, ссылок и упоминаний.

    Шаги:
    1. Удаляем строки-футеры с «источник/подписаться/via»;
    2. Удаляем ссылки (http(s), t.me, tg://);
    3. Удаляем @упоминания каналов/юзеров;
    4. (опц.) удаляем хештеги;
    5. Чистим лишние пробелы и переносы;
    6. Добавляем кастомный футер при необходимости;
    7. Обрезаем до max_length.
    """

    if not text:
        return ""

    cleaned = text

    for pattern in _FOOTER_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned)

    if remove_links:
        cleaned = _URL_PATTERN.sub("", cleaned)

    if remove_mentions:
        cleaned = _MENTION_PATTERN.sub("", cleaned)

    if remove_hashtags:
        cleaned = _HASHTAG_PATTERN.sub("", cleaned)

    cleaned = _MULTI_SPACES.sub(" ", cleaned)
    cleaned = _MULTI_NEWLINES.sub("\n\n", cleaned)
    cleaned = "\n".join(line.rstrip() for line in cleaned.splitlines())
    cleaned = cleaned.strip()

    if custom_footer:
        footer = custom_footer.strip()
        if footer:
            cleaned = f"{cleaned}\n\n{footer}".strip()

    if len(cleaned) > max_length:
        cleaned = cleaned[: max_length - 1].rstrip() + "…"

    return cleaned


def is_meaningful(text: str, min_length: int) -> bool:
    """Проверяет, что после очистки текста достаточно для публикации."""
    if not text:
        return False
    stripped = re.sub(r"\s+", " ", text).strip()
    return len(stripped) >= min_length
