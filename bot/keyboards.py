"""Inline-клавиатуры управляющего бота."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from config.settings import Settings


def main_menu(settings: Settings) -> InlineKeyboardMarkup:
    status = "🟢 Включено" if settings.enabled else "🔴 Выключено"
    realtime = "⚡️ Real-time: ВКЛ" if settings.realtime_mode else "⏰ По расписанию"
    rows = [
        [InlineKeyboardButton(text=f"Статус: {status}", callback_data="toggle_enabled")],
        [InlineKeyboardButton(text=realtime, callback_data="toggle_realtime")],
        [
            InlineKeyboardButton(text="📡 Каналы-источники", callback_data="menu_sources"),
            InlineKeyboardButton(text="🎯 Целевой канал", callback_data="menu_target"),
        ],
        [
            InlineKeyboardButton(text="⏱ Интервалы", callback_data="menu_intervals"),
            InlineKeyboardButton(text="🌙 Тихие часы", callback_data="menu_quiet"),
        ],
        [
            InlineKeyboardButton(text="✂️ Очистка текста", callback_data="menu_cleaning"),
            InlineKeyboardButton(text="📝 Подпись", callback_data="menu_footer"),
        ],
        [
            InlineKeyboardButton(text="📊 Статистика", callback_data="menu_stats"),
            InlineKeyboardButton(text="🔄 Обновить", callback_data="menu_main"),
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_main() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="« В меню", callback_data="menu_main")]]
    )


def sources_menu(channels: list[str]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="➕ Добавить канал", callback_data="src_add")],
    ]
    for ch in channels:
        rows.append(
            [
                InlineKeyboardButton(text=f"❌ {ch}", callback_data=f"src_del:{ch}"),
            ]
        )
    rows.append([InlineKeyboardButton(text="« В меню", callback_data="menu_main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def intervals_menu(settings: Settings) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"Публикация раз в: {settings.interval_minutes} мин",
                callback_data="int_set_publish",
            )
        ],
        [
            InlineKeyboardButton(
                text=f"Опрос каналов: {settings.check_interval_seconds} сек",
                callback_data="int_set_check",
            )
        ],
        [InlineKeyboardButton(text="« В меню", callback_data="menu_main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def quiet_hours_menu(quiet: list[int]) -> InlineKeyboardMarkup:
    quiet_set = set(quiet)
    rows: list[list[InlineKeyboardButton]] = []
    for start in range(0, 24, 6):
        row = []
        for hour in range(start, start + 6):
            mark = "🌙" if hour in quiet_set else "☀️"
            row.append(
                InlineKeyboardButton(
                    text=f"{mark}{hour:02d}",
                    callback_data=f"quiet_toggle:{hour}",
                )
            )
        rows.append(row)
    rows.append(
        [
            InlineKeyboardButton(text="🧹 Очистить", callback_data="quiet_clear"),
            InlineKeyboardButton(text="« В меню", callback_data="menu_main"),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cleaning_menu(settings: Settings) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"Публиковать медиа: {'✅' if settings.include_media else '❌'}",
                callback_data="clean_toggle_include_media",
            )
        ],
        [
            InlineKeyboardButton(
                text=f"Не дублировать материал: {'✅' if settings.dedupe_by_content else '❌'}",
                callback_data="clean_toggle_dedup",
            )
        ],
        [
            InlineKeyboardButton(
                text=f"Удалять ссылки: {'✅' if settings.remove_links else '❌'}",
                callback_data="clean_toggle_links",
            )
        ],
        [
            InlineKeyboardButton(
                text=f"Удалять @упоминания: {'✅' if settings.remove_mentions else '❌'}",
                callback_data="clean_toggle_mentions",
            )
        ],
        [
            InlineKeyboardButton(
                text=f"Пропускать только-медиа: {'✅' if settings.skip_media_only else '❌'}",
                callback_data="clean_toggle_media",
            )
        ],
        [
            InlineKeyboardButton(
                text=f"Пропускать пересылки: {'✅' if settings.skip_forwards else '❌'}",
                callback_data="clean_toggle_forwards",
            )
        ],
        [
            InlineKeyboardButton(
                text=f"Мин. длина: {settings.min_text_length}",
                callback_data="clean_set_min",
            ),
            InlineKeyboardButton(
                text=f"Макс. длина: {settings.max_text_length}",
                callback_data="clean_set_max",
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"При старте брать постов: {settings.initial_posts_count}",
                callback_data="clean_set_initial",
            )
        ],
        [InlineKeyboardButton(text="« В меню", callback_data="menu_main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def footer_menu(footer: str) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="✏️ Изменить подпись", callback_data="footer_set")],
    ]
    if footer:
        rows.append([InlineKeyboardButton(text="🧹 Очистить подпись", callback_data="footer_clear")])
    rows.append([InlineKeyboardButton(text="« В меню", callback_data="menu_main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cancel_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="✖ Отмена", callback_data="menu_main")]]
    )
