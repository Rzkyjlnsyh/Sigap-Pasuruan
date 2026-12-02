"""Tes foto di koran Kabar Pagi: bangun_html menyematkan foto (data-URI) utama + sorotan;
perkaya_daftar dipanggil dengan fail-soft (gagal tidak membatalkan koran)."""
from __future__ import annotations

from datetime import date

import pytest

from app.services import media_enrich
from app.services.morning_brief import bangun_html


@pytest.fixture()
def klien_dummy():
    """Klien dummy persis bentuk yang dipakai bangun_html."""
    return __import__("app.models", fromlist=["Klien"]).Klien(kode="uji", nama="Klien Uji")


def _items() -> list[dict]:
    def b(i, sent, topik, judul):
        return {"id": i, "judul": judul, "judul_bersih": judul, "lead": "isi berita cukup panjang untuk uji.",
                "media": "Media Uji", "tautan": "https://contoh.id/x", "topik": topik, "opd": "OPD",
                "sentimen": sent, "urgensi": 4 if sent == "negatif" else None, "krisis": False,
                "lokasi": "", "ringkas_ai": ""}
    return [
        b(1, "negatif", "Keamanan & kriminalitas", "Berita utama dengan foto di koran"),
        b(2, "positif", "Pemerintahan & pengumuman", "Sorotan satu juga bergambar"),
        b(3, "netral", "Pendidikan", "Sorotan dua tanpa foto"),
    ]


def test_bangun_html_menyematkan_foto(klien_dummy, monkeypatch, tmp_path):
    monkeypatch.setattr(media_enrich, "_DIR", tmp_path)
    # buat satu gambar palsu di tmp untuk utama
    gbr = tmp_path / "uji.png"
    gbr.write_bytes(b"\x89PNG fake")
    media = {
        1: {"url_asli": "https://contoh.id/1", "gambar_berkas": str(gbr), "deskripsi": "", "status": "ok"},
        2: {"url_asli": "https://contoh.id/2", "gambar_berkas": "", "deskripsi": "", "status": "ok"},
    }
    html = bangun_html(klien_dummy, _items(), date(2026, 10, 24), date(2026, 10, 25),
                       "296/2026", None, None, media)
    assert "data:image/png;base64," in html            # foto utama tersemat
    assert "utama bergambar" in html                   # layout grid dua kolom
    assert "Foto: Media Uji" in html                   # figcaption sumber
    assert "Sorotan Kemarin" in html                   # rubrik sorotan ada
    assert html.count("<figure") == 1                  # hanya utama yang punya foto


def test_bangun_html_tanpa_media_tetap_rapi(klien_dummy):
    html = bangun_html(klien_dummy, _items(), date(2026, 10, 24), date(2026, 10, 25),
                       "296/2026", None, None, None)
    assert "<figure" not in html
    assert "Berita Utama" in html and "Sorotan Kemarin" in html
