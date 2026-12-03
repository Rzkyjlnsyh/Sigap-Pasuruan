"""Tes enkripsi rahasia & konfigurasi penyedia AI lewat panel."""
from __future__ import annotations

from app.core import rahasia
from app.core.rahasia import dekripsi, enkripsi, samarkan
from app.db import session
from app.services import ai_provider


def test_enkripsi_bolak_balik():
    asli = "sk-uji-1234567890"
    sandi = enkripsi(asli)
    assert sandi.startswith("v1:") and asli not in sandi
    assert dekripsi(sandi) == asli


def test_enkripsi_beda_tiap_kali():
    assert enkripsi("sama") != enkripsi("sama")      # nonce acak


def test_tag_rusak_ditolak():
    sandi = enkripsi("rahasia")
    bagian = sandi.split(":")
    bagian[3] = "0" * len(bagian[3])
    assert dekripsi(":".join(bagian)) == ""


def test_format_ngawur_ditolak():
    assert dekripsi("bukan-format") == ""
    assert dekripsi("") == ""


def test_samarkan():
    assert samarkan("sk-4259983326b24d9f878ebcfa700d8c6d").endswith("8c6d")
    assert samarkan("pendek") == "••••"


def test_simpan_kunci_lalu_dipakai(client):
    s = session()
    try:
        awal = ai_provider.ringkasan(s)
        assert "kunci" not in awal or awal["kunci_ada"] in (True, False)

        hasil = ai_provider.simpan(s, "https://api.contoh.id/v1/chat/completions",
                                   "model-uji", "sk-contoh-abcdefgh")
        assert hasil["siap"] is True and hasil["sumber"] == "panel"
        assert hasil["kunci_ada"] is True and hasil["kunci_samar"].endswith("efgh")

        # simpan tanpa kunci → kunci lama dipertahankan
        lagi = ai_provider.simpan(s, "https://api.contoh.id/v1/chat/completions", "model-uji", None)
        assert lagi["kunci_ada"] is True

        # kunci tersimpan tidak polos di basis data
        from app.models import Pengaturan

        baris = s.get(Pengaturan, ai_provider.KUNCI_KEY)
        assert baris is not None and "sk-contoh" not in baris.nilai

        hapus = ai_provider.hapus_kunci(s)
        # kunci panel kosong; konfigurasi jatuh ke env (bila diisi) atau 'bawaan'
        from app.models import Pengaturan

        assert s.get(Pengaturan, ai_provider.KUNCI_KEY).nilai == ""
        assert hapus["url"] and hapus["model"]      # url & model tetap tersimpan
    finally:
        s.close()


def test_uji_tanpa_kunci_menolak(client, monkeypatch):
    s = session()
    try:
        monkeypatch.setattr(ai_provider, "konfigurasi",
                            lambda _s: ai_provider.KonfigurasiAI(url="https://x.id", model="m", kunci="", sumber="panel"))
        hasil = ai_provider.uji(s)
        assert hasil["ok"] is False and "Kunci" in hasil["pesan"]
    finally:
        s.close()


def test_kunci_di_db_tidak_pernah_bocor_ke_ringkasan():
    teks = rahasia.enkripsi("sk-sangat-rahasia-9999")
    assert "sk-sangat" not in rahasia.samarkan("sk-sangat-rahasia-9999")
    assert rahasia.dekripsi(teks) == "sk-sangat-rahasia-9999"
