"""Konfigurasi terpusat SIGAP — dibaca dari environment / berkas .env.

Rahasia (kunci API, sandi) hanya hidup di environment, tidak pernah ditulis ke log.
"""
from __future__ import annotations

import json
import os
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent          # .../sigap-app/backend
APP_ROOT = BASE_DIR.parent                                  # .../sigap-app
DATA_DIR = APP_ROOT / "data"

WIB_OFFSET_HOURS = 7


class Settings(BaseSettings):
    """Seluruh pengaturan lingkungan aplikasi."""

    model_config = SettingsConfigDict(
        env_file=str(APP_ROOT / ".env"),
        env_file_encoding="utf-8",
        env_prefix="sigap_",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- inti
    app_name: str = "SIGAP Pasuruan"
    environment: str = "production"            # production | development | test
    secret_key: str = ""                        # wajib diisi di production (mis. openssl rand -hex 32)
    database_url: str = f"sqlite:///{DATA_DIR / 'sigap.db'}"

    # ---- sesi & keamanan
    session_hours: int = 12
    # pembatas laju (bisa dilonggarkan saat uji lokal lewat SIGAP_BATAS_*)
    batas_login: int = 10                 # percobaan login per 15 menit per IP
    batas_api: int = 240                  # permintaan API per menit per IP
    cookie_name: str = "sigap_sesi"
    cookie_secure: bool = True                  # hanya kirim via HTTPS (dimatikan saat dev lokal)
    cors_origins: list[str] = []                # kosong = same-origin saja (produksi)
    hosts: Annotated[list[str], NoDecode] = []  # SIGAP_HOSTS: daftar Host diterima; kosong = semua
    console_hosts: Annotated[list[str], NoDecode] = []  # SIGAP_CONSOLE_HOSTS: host khusus konsol pemilik (mis. agent.wonten.tech)

    @field_validator("cors_origins", "hosts", "console_hosts", mode="before")
    @classmethod
    def _daftar_csv(cls, v):
        """Terima CSV (`a,b`) maupun JSON (`["a","b"]`) dari env."""
        if isinstance(v, str):
            v = v.strip()
            return json.loads(v) if v.startswith("[") else [x.strip() for x in v.split(",") if x.strip()]
        return v

    @model_validator(mode="after")
    def _nama_lama_llm(self):
        """Kompatibilitas: kunci gaya lama SIGAP_DEEPSEEK_API_KEY tetap dibaca."""
        if not self.llm_api_key:
            self.llm_api_key = (
                os.environ.get("SIGAP_LLM_API_KEY")
                or os.environ.get("SIGAP_DEEPSEEK_API_KEY")
                or ""
            ).strip()
        return self

    # ---- kunci layanan eksternal (kosong = fitur terkait nonaktif dengan anggapan jujur)
    # LLM netral provider: URL, kunci, dan model bebas vendor (OpenAI-compatible).
    # SIGAP_LLM_API_URL contoh: https://api.deepseek.com/chat/completions
    # Bawaan: DeepSeek (OpenAI-compatible). Bisa diganti vendor lain lewat env.
    llm_api_url: str = "https://api.deepseek.com/chat/completions"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    youtube_api_key: str = ""
    telegram_token: str = ""                     # token bot Telegram
    telegram_api_base: str = "https://api.telegram.org"

    # ---- SMTP (email peringatan)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""
    smtp_from: str = ""

    # ---- WhatsApp gateway (POST JSON {"to","message"})
    wa_webhook: str = ""
    wa_token: str = ""

    # ---- notifikasi pemilik (kesehatan sistem)
    owner_email: str = ""
    owner_telegram: str = ""
    owner_wa: str = ""

    # ---- cadangan
    backup_dir: str = str(DATA_DIR / "backups")
    backup_rsync_target: str = ""               # opsional user@host:/path

    # ---- lisensi (badge topbar; satu periode untuk semua klien selama masih 1 tenant)
    lisensi_klien: str = "Pemerintah Kabupaten Pasuruan"
    lisensi_mulai: date = date(2026, 2, 1)
    lisensi_sampai: date = date(2027, 2, 28)

    # ---- scheduler & sinkronisasi hybrid (hub <-> klien)
    scheduler_enabled: bool = True
    sync_mode: str = "hub"                      # hub (mesin crawler pusat) | klien (dasbor tenant jarak jauh)
    sync_hub_url: str = ""                      # contoh: https://agent.wonten.tech
    sync_api_key: str = ""                      # kunci sgp_... milik tenant
    sync_interval_minutes: int = 15             # interval tarik data dari hub (menit)
    sync_batch_limit: int = 200                 # batas item per halaman tarik

    @property
    def is_prod(self) -> bool:
        return self.environment == "production"

    def validate_production(self) -> list[str]:
        """Kembalikan daftar masalah konfigurasi yang membatalkan produksi."""
        galat = []
        if self.is_prod:
            if len(self.secret_key) < 32:
                galat.append("SIGAP_SECRET_KEY wajib >= 32 karakter acak.")
            if not self.cookie_secure and self.environment != "test":
                galat.append("SIGAP_COOKIE_SECURE harus true di produksi.")
        return galat


@lru_cache
def get_settings() -> Settings:
    return Settings()
