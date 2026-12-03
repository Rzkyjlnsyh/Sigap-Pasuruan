"""Tes konfigurasi LLM netral provider (bawaan DeepSeek).

Memastikan: alamat/model bisa diganti lewat env, kunci kosong = fitur mati jujur,
dan kunci gaya lama (SIGAP_DEEPSEEK_API_KEY) tetap terbaca.
"""
from __future__ import annotations

import os

import pytest

from app.config import get_settings


@pytest.fixture(autouse=True)
def _bersihkan_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_bawaan_ke_deepseek():
    st = get_settings()
    assert st.llm_api_url.endswith("/chat/completions")
    assert st.llm_model == "deepseek-chat"


def test_tanpa_kunci_fitur_mati(monkeypatch):
    from app.services import llm

    monkeypatch.setenv("SIGAP_LLM_API_KEY", "")
    monkeypatch.delenv("SIGAP_DEEPSEEK_API_KEY", raising=False)
    get_settings.cache_clear()
    assert llm.kunci_tersedia() is False


def test_kunci_baru_aktif(monkeypatch):
    from app.services import llm

    monkeypatch.setenv("SIGAP_LLM_API_KEY", "kunci-uji")
    get_settings.cache_clear()
    assert llm.kunci_tersedia() is True


def test_kunci_lama_tetap_terbaca(monkeypatch):
    from app.services import llm

    monkeypatch.setenv("SIGAP_LLM_API_KEY", "")       # kosongkan env (menimpa .env)
    monkeypatch.setenv("SIGAP_DEEPSEEK_API_KEY", "kunci-lama")
    get_settings.cache_clear()
    assert get_settings().llm_api_key == "kunci-lama"
    assert llm.kunci_tersedia() is True
    os.environ.pop("SIGAP_DEEPSEEK_API_KEY", None)


def test_vendor_lain_lewat_env(monkeypatch):
    monkeypatch.setenv("SIGAP_LLM_API_URL", "https://llm.contoh.id/v1/chat/completions")
    monkeypatch.setenv("SIGAP_LLM_MODEL", "model-lokal")
    get_settings.cache_clear()
    st = get_settings()
    assert st.llm_api_url.startswith("https://llm.contoh.id")
    assert st.llm_model == "model-lokal"


def test_model_pengaturan_db_diutamakan():
    from app.services import llm

    assert llm.model_aktif({"llm_model": "model-dari-panel"}) == "model-dari-panel"
    assert llm.model_aktif({}) == "deepseek-chat"


def test_panggil_llm_tanpa_kunci_menolak_dengan_pesan(monkeypatch):
    """Tanpa kunci, panggilan ditolak cepat dengan pesan yang bisa ditindaklanjuti."""
    from app.services import llm

    monkeypatch.setenv("SIGAP_LLM_API_KEY", "")
    monkeypatch.delenv("SIGAP_DEEPSEEK_API_KEY", raising=False)
    get_settings.cache_clear()
    hasil, galat = llm.panggil_llm(None, [{"judul": "x", "ringkas": "", "media": ""}], {}, "uji")
    assert hasil == [] and galat == "kunci LLM tidak tersedia"
