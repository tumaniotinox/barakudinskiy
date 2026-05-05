"""Точка входа: запускает Telethon-парсер, планировщик и aiogram-бота."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from dotenv import load_dotenv

from bot.handlers import register_handlers
from config.settings import content_hashes, seen_store, settings_manager
from parser.client import build_parser_from_env
from parser.scheduler import PostingService
from utils.logger import setup_logging

logger = logging.getLogger(__name__)


async def amain() -> None:
    load_dotenv()
    setup_logging()

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN не задан. Заполните .env по примеру .env.example.")

    bot = Bot(
        token=bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    await settings_manager.load()
    await seen_store.load()
    await content_hashes.load()

    parser = build_parser_from_env()
    await parser.start()

    service = PostingService(
        bot=bot,
        parser=parser,
        settings_manager=settings_manager,
        seen_store=seen_store,
        content_hashes=content_hashes,
    )
    register_handlers(dp, bot, settings_manager, service.queue_size)

    await service.start()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _shutdown() -> None:
        if not stop_event.is_set():
            logger.info("Получен сигнал остановки.")
            stop_event.set()

    if os.name != "nt":
        for sig in (signal.SIGINT, signal.SIGTERM):
            with suppress(NotImplementedError):
                loop.add_signal_handler(sig, _shutdown)

    polling_task = asyncio.create_task(
        dp.start_polling(bot, handle_signals=False), name="aiogram-polling"
    )

    try:
        done, _ = await asyncio.wait(
            {polling_task, asyncio.create_task(stop_event.wait(), name="stop-wait")},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in done:
            with suppress(Exception):
                task.result()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        logger.info("Останавливаемся…")
        await service.stop()
        await parser.stop()
        await dp.stop_polling()
        polling_task.cancel()
        with suppress(BaseException):
            await polling_task
        with suppress(BaseException):
            await bot.session.close()


def main() -> None:
    try:
        asyncio.run(amain())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
