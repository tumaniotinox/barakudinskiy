"""Обработчики команд управляющего бота (aiogram 3)."""

from __future__ import annotations

import logging
from typing import Awaitable, Callable

from aiogram import Bot, Dispatcher, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards import (
    back_to_main,
    cancel_menu,
    cleaning_menu,
    footer_menu,
    intervals_menu,
    main_menu,
    quiet_hours_menu,
    sources_menu,
)
from bot.states import BotStates
from config.settings import Settings, SettingsManager

logger = logging.getLogger(__name__)


def _norm_channel(text: str) -> str:
    text = text.strip()
    if text.startswith("https://t.me/"):
        text = text.removeprefix("https://t.me/")
    if text.startswith("t.me/"):
        text = text.removeprefix("t.me/")
    if text and not text.startswith("@") and not text.lstrip("-").isdigit():
        text = "@" + text
    return text


def build_router(
    settings_manager: SettingsManager,
    queue_size_provider: Callable[[], Awaitable[int]],
) -> Router:
    router = Router(name="control-bot")

    async def is_admin(user_id: int) -> bool:
        s = await settings_manager.get()
        return user_id in s.admin_ids

    async def bootstrap_admin_if_empty(user_id: int) -> bool:
        """Если список админов пуст — назначаем первого вошедшего админом."""
        s = await settings_manager.get()
        if not s.admin_ids:
            await settings_manager.update(admin_ids=[user_id])
            logger.info("Bootstrap: пользователь %s назначен админом.", user_id)
            return True
        return False

    async def deny(message_or_call: Message | CallbackQuery) -> None:
        text = "У вас нет доступа к этому боту."
        if isinstance(message_or_call, CallbackQuery):
            await safe_answer(message_or_call, text, show_alert=True)
        else:
            await message_or_call.answer(text)

    async def safe_answer(call: CallbackQuery, text: str | None = None, show_alert: bool = False) -> None:
        """Игнорирует устаревшие callback-запросы (старые нажатия после рестарта)."""
        try:
            if text:
                await call.answer(text, show_alert=show_alert)
            else:
                await call.answer()
        except TelegramBadRequest:
            pass

    async def safe_edit_text(call: CallbackQuery, text: str, **kwargs) -> None:
        try:
            await call.message.edit_text(text, **kwargs)
        except TelegramBadRequest:
            try:
                await call.message.answer(text, **kwargs)
            except TelegramBadRequest:
                pass

    async def show_main(target: Message | CallbackQuery, settings: Settings) -> None:
        mode_line = (
            "Режим: <b>⚡️ Real-time</b> (как только нашли пост — сразу публикуем)"
            if settings.realtime_mode
            else f"Режим: <b>⏰ По расписанию</b> (раз в {settings.interval_minutes} мин)"
        )
        text = (
            "<b>Панель управления парсером</b>\n\n"
            f"Статус: {'🟢 Включено' if settings.enabled else '🔴 Выключено'}\n"
            f"{mode_line}\n"
            f"Целевой канал: <code>{settings.target_channel or 'не задан'}</code>\n"
            f"Источников: <b>{len(settings.source_channels)}</b>\n"
            f"Опрос: <b>{settings.check_interval_seconds}</b> сек\n"
            f"Тихих часов: <b>{len(settings.quiet_hours)}</b>\n"
            f"Дедуп материала: {'✅' if settings.dedupe_by_content else '❌'}"
        )
        kb = main_menu(settings)
        if isinstance(target, CallbackQuery):
            await safe_edit_text(target, text, reply_markup=kb)
            await safe_answer(target)
        else:
            await target.answer(text, reply_markup=kb)

    @router.message(CommandStart())
    async def cmd_start(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            became_admin = await bootstrap_admin_if_empty(message.from_user.id)
            if not became_admin:
                await deny(message)
                return
            await message.answer(
                "Вы назначены администратором этого бота. Доступ к настройкам открыт."
            )
        await state.clear()
        s = await settings_manager.get()
        await show_main(message, s)

    @router.message(Command("menu"))
    async def cmd_menu(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        await state.clear()
        s = await settings_manager.get()
        await show_main(message, s)

    @router.message(Command("id"))
    async def cmd_id(message: Message) -> None:
        await message.answer(f"Ваш id: <code>{message.from_user.id}</code>")

    @router.callback_query(F.data == "menu_main")
    async def cb_menu_main(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await state.clear()
        s = await settings_manager.get()
        await show_main(call, s)

    @router.callback_query(F.data == "toggle_enabled")
    async def cb_toggle(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        s = await settings_manager.update(enabled=not s.enabled)
        await show_main(call, s)

    @router.callback_query(F.data == "toggle_realtime")
    async def cb_toggle_rt(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        s = await settings_manager.update(realtime_mode=not s.realtime_mode)
        await show_main(call, s)

    # === Источники ===

    @router.callback_query(F.data == "menu_sources")
    async def cb_sources(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        text = (
            "<b>Каналы-источники</b>\n\n"
            + ("\n".join(f"• <code>{c}</code>" for c in s.source_channels) or "<i>пока пусто</i>")
            + "\n\nДобавьте @username канала или ссылку t.me/..."
        )
        await call.message.edit_text(text, reply_markup=sources_menu(s.source_channels))
        await safe_answer(call)

    @router.callback_query(F.data == "src_add")
    async def cb_src_add(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await state.set_state(BotStates.waiting_source_to_add)
        await call.message.edit_text(
            "Пришлите @username канала, ссылку t.me/... или числовой id. "
            "Можно сразу несколько, по одному в строке.",
            reply_markup=cancel_menu(),
        )
        await safe_answer(call)

    @router.message(BotStates.waiting_source_to_add)
    async def msg_src_add(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        s = await settings_manager.get()
        sources = list(s.source_channels)
        added: list[str] = []
        for line in (message.text or "").splitlines():
            ch = _norm_channel(line)
            if not ch:
                continue
            if ch not in sources:
                sources.append(ch)
                added.append(ch)
        s = await settings_manager.update(source_channels=sources)
        await state.clear()
        await message.answer(
            f"Добавлено: {len(added)}\n" + ("\n".join(f"• {c}" for c in added) if added else "—"),
            reply_markup=back_to_main(),
        )

    @router.callback_query(F.data.startswith("src_del:"))
    async def cb_src_del(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        target = call.data.split(":", 1)[1]
        s = await settings_manager.get()
        sources = [c for c in s.source_channels if c != target]
        s = await settings_manager.update(source_channels=sources)
        await call.message.edit_reply_markup(reply_markup=sources_menu(s.source_channels))
        await safe_answer(call, f"Удалён {target}")

    # === Целевой канал ===

    @router.callback_query(F.data == "menu_target")
    async def cb_target(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        await state.set_state(BotStates.waiting_target_channel)
        await call.message.edit_text(
            f"Текущий: <code>{s.target_channel or 'не задан'}</code>\n\n"
            "Пришлите @username канала или числовой id.\n"
            "<i>Бот должен быть админом этого канала с правом публиковать сообщения.</i>",
            reply_markup=cancel_menu(),
        )
        await safe_answer(call)

    @router.message(BotStates.waiting_target_channel)
    async def msg_target(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        target = _norm_channel(message.text or "")
        await settings_manager.update(target_channel=target)
        await state.clear()
        await message.answer(f"Целевой канал: <code>{target}</code>", reply_markup=back_to_main())

    # === Интервалы ===

    @router.callback_query(F.data == "menu_intervals")
    async def cb_intervals(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        await call.message.edit_text(
            "<b>Интервалы</b>\n\n"
            "• <i>Публикация раз в N минут</i> — как часто бот выкладывает следующий пост из очереди.\n"
            "• <i>Опрос каналов</i> — как часто проверяем источники на новые посты.",
            reply_markup=intervals_menu(s),
        )
        await safe_answer(call)

    @router.callback_query(F.data == "int_set_publish")
    async def cb_int_pub(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await state.set_state(BotStates.waiting_publish_interval)
        await call.message.edit_text(
            "Введите интервал публикации в минутах (целое число от 1 до 1440).",
            reply_markup=cancel_menu(),
        )
        await safe_answer(call)

    @router.message(BotStates.waiting_publish_interval)
    async def msg_int_pub(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        text = (message.text or "").strip()
        if not text.isdigit() or not (1 <= int(text) <= 1440):
            await message.answer("Нужно целое число от 1 до 1440. Попробуйте ещё раз.")
            return
        s = await settings_manager.update(interval_minutes=int(text))
        await state.clear()
        await message.answer(
            f"Интервал публикации: {s.interval_minutes} мин", reply_markup=back_to_main()
        )

    @router.callback_query(F.data == "int_set_check")
    async def cb_int_chk(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await state.set_state(BotStates.waiting_check_interval)
        await call.message.edit_text(
            "Введите интервал опроса каналов в секундах (от 30 до 3600).",
            reply_markup=cancel_menu(),
        )
        await safe_answer(call)

    @router.message(BotStates.waiting_check_interval)
    async def msg_int_chk(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        text = (message.text or "").strip()
        if not text.isdigit() or not (30 <= int(text) <= 3600):
            await message.answer("Нужно число от 30 до 3600. Попробуйте ещё раз.")
            return
        s = await settings_manager.update(check_interval_seconds=int(text))
        await state.clear()
        await message.answer(
            f"Опрос каналов: {s.check_interval_seconds} сек", reply_markup=back_to_main()
        )

    # === Тихие часы ===

    @router.callback_query(F.data == "menu_quiet")
    async def cb_quiet(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        await call.message.edit_text(
            "<b>Тихие часы</b>\nНажмите на час, чтобы включить/выключить тишину в этот час "
            "(локальное время сервера).",
            reply_markup=quiet_hours_menu(s.quiet_hours),
        )
        await safe_answer(call)

    @router.callback_query(F.data.startswith("quiet_toggle:"))
    async def cb_quiet_toggle(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        hour = int(call.data.split(":", 1)[1])
        s = await settings_manager.get()
        quiet = list(s.quiet_hours)
        if hour in quiet:
            quiet.remove(hour)
        else:
            quiet.append(hour)
        s = await settings_manager.update(quiet_hours=sorted(quiet))
        await call.message.edit_reply_markup(reply_markup=quiet_hours_menu(s.quiet_hours))
        await safe_answer(call)

    @router.callback_query(F.data == "quiet_clear")
    async def cb_quiet_clear(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.update(quiet_hours=[])
        await call.message.edit_reply_markup(reply_markup=quiet_hours_menu(s.quiet_hours))
        await safe_answer(call, "Очищено")

    # === Очистка ===

    @router.callback_query(F.data == "menu_cleaning")
    async def cb_cleaning(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        await call.message.edit_text(
            "<b>Правила очистки текста</b>",
            reply_markup=cleaning_menu(s),
        )
        await safe_answer(call)

    @router.callback_query(F.data.startswith("clean_toggle_"))
    async def cb_clean_toggle(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        kind = call.data.removeprefix("clean_toggle_")
        s = await settings_manager.get()
        mapping = {
            "links": "remove_links",
            "mentions": "remove_mentions",
            "media": "skip_media_only",
            "forwards": "skip_forwards",
            "include_media": "include_media",
            "dedup": "dedupe_by_content",
        }
        attr = mapping.get(kind)
        if not attr:
            await safe_answer(call)
            return
        s = await settings_manager.update(**{attr: not getattr(s, attr)})
        await call.message.edit_reply_markup(reply_markup=cleaning_menu(s))
        await safe_answer(call)

    @router.callback_query(F.data == "clean_set_min")
    async def cb_clean_min(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await state.set_state(BotStates.waiting_min_length)
        await call.message.edit_text(
            "Минимальная длина поста после очистки (от 0 до 4000):",
            reply_markup=cancel_menu(),
        )
        await safe_answer(call)

    @router.message(BotStates.waiting_min_length)
    async def msg_min(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        text = (message.text or "").strip()
        if not text.isdigit() or not (0 <= int(text) <= 4000):
            await message.answer("Нужно число от 0 до 4000.")
            return
        await settings_manager.update(min_text_length=int(text))
        await state.clear()
        await message.answer(f"Мин. длина: {text}", reply_markup=back_to_main())

    @router.callback_query(F.data == "clean_set_max")
    async def cb_clean_max(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await state.set_state(BotStates.waiting_max_length)
        await call.message.edit_text(
            "Максимальная длина поста (от 100 до 4096, по умолчанию 4000):",
            reply_markup=cancel_menu(),
        )
        await safe_answer(call)

    @router.message(BotStates.waiting_max_length)
    async def msg_max(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        text = (message.text or "").strip()
        if not text.isdigit() or not (100 <= int(text) <= 4096):
            await message.answer("Нужно число от 100 до 4096.")
            return
        await settings_manager.update(max_text_length=int(text))
        await state.clear()
        await message.answer(f"Макс. длина: {text}", reply_markup=back_to_main())

    @router.callback_query(F.data == "clean_set_initial")
    async def cb_clean_initial(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await state.set_state(BotStates.waiting_initial_count)
        await call.message.edit_text(
            "Сколько последних постов брать с каждого канала при первом старте? (1–20)",
            reply_markup=cancel_menu(),
        )
        await safe_answer(call)

    @router.message(BotStates.waiting_initial_count)
    async def msg_initial(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        text = (message.text or "").strip()
        if not text.isdigit() or not (1 <= int(text) <= 20):
            await message.answer("Нужно число от 1 до 20.")
            return
        await settings_manager.update(initial_posts_count=int(text))
        await state.clear()
        await message.answer(
            f"При первом старте будет браться {text} последних постов с канала.",
            reply_markup=back_to_main(),
        )

    # === Подпись ===

    @router.callback_query(F.data == "menu_footer")
    async def cb_footer(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        text = (
            "<b>Подпись</b>\n\n"
            + (f"Текущая:\n<code>{s.custom_footer}</code>" if s.custom_footer else "<i>не задана</i>")
        )
        await call.message.edit_text(text, reply_markup=footer_menu(s.custom_footer))
        await safe_answer(call)

    @router.callback_query(F.data == "footer_set")
    async def cb_footer_set(call: CallbackQuery, state: FSMContext) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await state.set_state(BotStates.waiting_footer)
        await call.message.edit_text(
            "Пришлите текст подписи. Он будет добавляться в конец каждого поста.",
            reply_markup=cancel_menu(),
        )
        await safe_answer(call)

    @router.message(BotStates.waiting_footer)
    async def msg_footer(message: Message, state: FSMContext) -> None:
        if not await is_admin(message.from_user.id):
            await deny(message)
            return
        await settings_manager.update(custom_footer=(message.text or "").strip())
        await state.clear()
        await message.answer("Подпись сохранена.", reply_markup=back_to_main())

    @router.callback_query(F.data == "footer_clear")
    async def cb_footer_clear(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        await settings_manager.update(custom_footer="")
        s = await settings_manager.get()
        await call.message.edit_text("Подпись очищена.", reply_markup=footer_menu(s.custom_footer))
        await safe_answer(call)

    # === Статистика ===

    @router.callback_query(F.data == "menu_stats")
    async def cb_stats(call: CallbackQuery) -> None:
        if not await is_admin(call.from_user.id):
            await deny(call)
            return
        s = await settings_manager.get()
        try:
            qsize = await queue_size_provider()
        except Exception:  # noqa: BLE001
            qsize = -1
        text = (
            "<b>📊 Статистика</b>\n\n"
            f"Постов в очереди: <b>{qsize}</b>\n"
            f"Источников: <b>{len(s.source_channels)}</b>\n"
            f"Целевой канал: <code>{s.target_channel or '—'}</code>\n"
            f"Интервал публикации: <b>{s.interval_minutes}</b> мин\n"
            f"Опрос: <b>{s.check_interval_seconds}</b> сек\n"
            f"Тихих часов: <b>{len(s.quiet_hours)}</b>\n"
            f"Состояние: {'🟢 Вкл' if s.enabled else '🔴 Выкл'}"
        )
        await call.message.edit_text(text, reply_markup=back_to_main())
        await safe_answer(call)

    return router


def register_handlers(
    dp: Dispatcher,
    bot: Bot,
    settings_manager: SettingsManager,
    queue_size_provider: Callable[[], Awaitable[int]],
) -> None:
    dp.include_router(build_router(settings_manager, queue_size_provider))
