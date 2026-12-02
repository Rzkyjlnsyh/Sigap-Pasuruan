"""Menjamin SELURUH modul bisa di-import (menangkap syntax error yang tak tersentuh suite lain)."""
from __future__ import annotations

import importlib
import pkgutil


def test_semua_modul_app_bisa_diimport():
    """Walk seluruh paket `app` dan import tiap modul — syntax error/rusak mana pun tertangkap di sini."""
    import app

    gagal: list[tuple[str, str]] = []
    for mod in pkgutil.walk_packages(app.__path__, prefix="app."):
        if mod.name.endswith("cli"):  # CLI interaktif tetap boleh di-import (tidak dieksekusi)
            continue
        try:
            importlib.import_module(mod.name)
        except Exception as e:
            gagal.append((mod.name, f"{type(e).__name__}: {e}"))
    assert not gagal, f"modul gagal di-import: {gagal}"


def test_semua_service_diimport_ulang_dari_nol():
    for nama in (
        "app.services.classifier", "app.services.settings", "app.services.llm",
        "app.services.analytics", "app.services.agents", "app.services.exporter",
        "app.services.reports", "app.services.morning_brief", "app.services.backup",
        "app.services.notifier", "app.services.social_monitor", "app.services.youtube",
        "app.services.sheet_import", "app.services.pipeline.crawler",
        "app.services.pipeline.cleaner", "app.services.pipeline.runner",
        "app.core.security", "app.core.deps", "app.core.audit", "app.core.rate_limit",
        "app.api.auth", "app.api.dashboard", "app.api.kelola", "app.api.ops", "app.api.admin",
        "app.scheduler", "app.seed.seed",
    ):
        importlib.reload(importlib.import_module(nama))
