"""Тесты очистки текста."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils.text_cleaner import clean_text, is_meaningful  # noqa: E402


def test_removes_links_and_mentions() -> None:
    src = (
        "Главная новость: компания выпустила новый продукт.\n\n"
        "Подробности здесь https://t.me/channel_name\n"
        "Подписывайтесь на @some_channel и читайте больше!"
    )
    cleaned = clean_text(src, remove_links=True, remove_mentions=True)
    assert "https://" not in cleaned
    assert "t.me" not in cleaned
    assert "@some_channel" not in cleaned
    assert "Подписывайтесь" not in cleaned
    assert "Главная новость" in cleaned


def test_removes_footer_with_emoji_arrow() -> None:
    src = (
        "Текст поста.\n"
        "👉 Подписаться на наш канал @abc"
    )
    cleaned = clean_text(src)
    assert "Подписаться" not in cleaned
    assert "@abc" not in cleaned
    assert "Текст поста." in cleaned


def test_custom_footer_appended() -> None:
    src = "Просто текст."
    cleaned = clean_text(src, custom_footer="— моя подпись")
    assert cleaned.endswith("— моя подпись")


def test_max_length_truncates() -> None:
    src = "x" * 5000
    cleaned = clean_text(src, max_length=100)
    assert len(cleaned) <= 100


def test_is_meaningful() -> None:
    assert is_meaningful("Привет, как дела? Это длинный текст.", min_length=10)
    assert not is_meaningful("   ", min_length=1)
    assert not is_meaningful("hi", min_length=10)


def test_empty_input() -> None:
    assert clean_text("") == ""


def test_keeps_paragraphs() -> None:
    src = "Абзац 1.\n\nАбзац 2.\n\n\n\nАбзац 3."
    cleaned = clean_text(src)
    assert cleaned.count("\n\n") == 2
    assert "Абзац 1." in cleaned
    assert "Абзац 3." in cleaned


def test_removes_subscribe_with_flag() -> None:
    src = (
        "Госсекретарь США заявил о завершении операции «Эпическая ярость» против Ирана.\n"
        "🇷🇺Дмитрий Никотин. Подпишись на МАХ канал!"
    )
    cleaned = clean_text(src)
    assert "Подпишись" not in cleaned
    assert "Дмитрий Никотин" not in cleaned
    assert "МАХ канал" not in cleaned
    assert "Эпическая ярость" in cleaned


def test_removes_subscribe_inline_anywhere() -> None:
    variants = [
        "Какая-то новость.\nНе забудь подписаться на канал!",
        "Текст\n👉 Подпишитесь чтобы не пропустить",
        "Текст\nПрисоединяйтесь к нашему сообществу!",
    ]
    for src in variants:
        cleaned = clean_text(src)
        assert "подписаться" not in cleaned.lower()
        assert "подпишитесь" not in cleaned.lower()
        assert "присоединяйтесь" not in cleaned.lower()
