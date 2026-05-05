"""Тесты для SettingsManager и SeenStore."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_seen_store_keeps_buffer_small(tmp_path, monkeypatch) -> None:
    import config.settings as cfg

    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfg, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(cfg, "SEEN_FILE", tmp_path / "seen.json")
    monkeypatch.setattr(cfg, "MAX_SEEN_PER_CHANNEL", 50)

    store = cfg.SeenStore()

    async def run() -> None:
        for i in range(120):
            await store.mark_seen("@chan", i)
        last = await store.get_last_id("@chan")
        assert last == 119
        # Размер буфера ограничен.
        assert len(store._data["@chan"]) <= 50

    asyncio.run(run())


def test_settings_roundtrip(tmp_path, monkeypatch) -> None:
    import config.settings as cfg

    monkeypatch.setattr(cfg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(cfg, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(cfg, "SEEN_FILE", tmp_path / "seen.json")

    mgr = cfg.SettingsManager()

    async def run() -> None:
        s = await mgr.load()
        assert s.enabled is True
        await mgr.update(enabled=False, interval_minutes=15, source_channels=["@a", "@b"])
        # Перечитываем с диска.
        mgr2 = cfg.SettingsManager()
        s2 = await mgr2.load()
        assert s2.enabled is False
        assert s2.interval_minutes == 15
        assert s2.source_channels == ["@a", "@b"]

    asyncio.run(run())
