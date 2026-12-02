"""Uji dua penjagaan yang gampang rusak tanpa disadari:

1. Kunci siklus pipeline — dua siklus bersamaan harus melewati, bukan merangas dua kali.
2. `morning_brief.buat` menerima tanggal sebagai string ISO dari pemanggil API/CLI.
"""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from app.services.pipeline import runner


def test_siklus_kedua_dilewati(monkeypatch):
    dipanggil = []
    monkeypatch.setattr(runner, "_siklus", lambda s, **kw: dipanggil.append(1) or {"baru": 1})

    assert runner._KUNCI_SIKLUS.acquire(blocking=False)
    try:
        h = runner.jalankan(None)
        assert h["dilewati"] is True and dipanggil == []
    finally:
        runner._KUNCI_SIKLUS.release()

    assert runner.jalankan(None) == {"baru": 1}  # kunci dilepas → siklus jalan lagi


def test_koran_terima_tanggal_string(monkeypatch, tmp_path):
    from app.services import morning_brief as mb
    from app.services import reports, settings

    monkeypatch.setattr(mb, "DIR_KORAN", tmp_path)
    monkeypatch.setattr(mb, "_berita_kemarin", lambda s, kid, t: [])
    monkeypatch.setattr(mb, "_sosmed_kemarin", lambda s, kid, t: [])
    monkeypatch.setattr(mb, "_klasemen", lambda s, kid, t: [])
    monkeypatch.setattr(mb, "bangun_html", lambda *a, **kw: "<html></html>")
    monkeypatch.setattr(reports, "cetak_pdf", lambda html_path, pdf_path: (None, "uji"))
    monkeypatch.setattr(settings, "ambang", lambda s: {})

    k = SimpleNamespace(id=1, kode="uji")
    h = mb.buat(None, k, "2026-11-26")
    assert h["tanggal_berita"] == "2026-11-26"
    assert h["tanggal_edisi"] == (dt.date(2026, 11, 26) + dt.timedelta(days=1)).isoformat()
