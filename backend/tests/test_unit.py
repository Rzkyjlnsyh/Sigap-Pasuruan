"""Tes unit: keamanan (sandi, sesi, URL, origin) + klasifikasi leksikon + ekspor."""
from __future__ import annotations

from app.core.security import (
    api_key_baru,
    api_key_sah_format,
    cek_sandi,
    hash_sandi,
    origin_sah,
    sandi_layak,
    sidik,
    url_aman,
)


def test_hash_dan_cek_sandi():
    h = hash_sandi("SandiKuat12345")
    assert h.startswith("pbkdf2_sha256$")
    assert cek_sandi("SandiKuat12345", h)
    assert not cek_sandi("SalahSekali123", h)
    assert not cek_sandi("SandiKuat12345", "format-rusuak")
    # hash unik per panggilan (garam acak)
    assert hash_sandi("SandiKuat12345") != h


def test_kebijakan_sandi():
    assert sandi_layak("SandiKuat12345") is None
    assert "12 karakter" in sandi_layak("Pendek1a")
    assert "huruf besar" in sandi_layak("sandalkecil123")


def test_url_aman():
    assert url_aman("https://example.com/berita")
    assert url_aman("http://example.com")
    assert not url_aman("javascript:alert(1)")
    assert not url_aman("data:text/html;base64,xxx")
    assert not url_aman("file:///etc/passwd")
    assert not url_aman("")
    assert not url_aman("bukan url")


def test_origin_check():
    assert origin_sah(None, "apa.saja")            # klien non-peramban
    assert origin_sah("https://sigap.id", "sigap.id")
    assert not origin_sah("https://jahat.id", "sigap.id")


def test_sidik_dan_api_key():
    t = api_key_baru()
    assert api_key_sah_format(t)
    assert not api_key_sah_format("sgp_pendek")
    assert sidik("abc") == sidik("abc") != sidik("abd")


# ---------------------------------------------------------------- klasifikasi
from app.services.classifier import cocok_kata_kunci, klasifikasi_leksikon, norm, tanpa_html  # noqa: E402

KATEGORI = [{"id": 1, "pola": r"\b(jalan rusak|jembatan)\b", "topik": "Infrastruktur", "opd": "DPUPR"}]
AMB = {"skor_negatif": 2, "skor_positif": -1}


def test_norm_dan_tanpa_html():
    assert norm("Jalan RUSAK, di Bangil!") == "jalan rusak di bangil"
    assert tanpa_html("<a href='x'>teks</a> lain") == "teks lain"
    assert tanpa_html("<p>terpotong <img src='x") == "terpotong"  # tag terpotong di ujung dibuang


def test_cocok_kata_kunci():
    assert cocok_kata_kunci("bupati pasuruan meresmikan", "bupati pasuruan")
    assert cocok_kata_kunci("pasuruan punya bupati baru", "bupati pasuruan")  # urutan bebas
    assert not cocok_kata_kunci("kota malang", "pasuruan")


def test_klasifikasi_negatif_lokasi():
    # dua kata negatif (rusak + ambruk) → skor 2, memenuhi ambang skor_negatif=2
    k = klasifikasi_leksikon("Jalan rusak dan ambruk di Kecamatan Bangil", "", "", KATEGORI, AMB)
    assert k["sentimen"] == "negatif"
    assert k["topik"] == "Infrastruktur"
    assert k["opd"] == "DPUPR"
    assert k["lokasi"] == "Bangil"
    assert k["presisi"] == "T3"
    assert k["wilayah_jenis"] == "Tidak disebut"  # hanya sebut kecamatan, tanpa kata "pemkab/kabupaten pasuruan"


def test_klasifikasi_positif():
    k = klasifikasi_leksikon("Pemkab pasuruan diapresiasi karena kebersihan berhasil", "", "", KATEGORI, AMB)
    assert k["sentimen"] == "positif"
    assert k["topik"] == "Lain-lain / belum terklasifikasi"  # tak cocok kategori contoh


def test_klasifikasi_poi_t1():
    k = klasifikasi_leksikon("Kecelakaan di terminal pandaan", "", "", KATEGORI, AMB)
    assert k["lokasi"] == "Pandaan"
    assert k["presisi"] == "T1"


# ---------------------------------------------------------------- ekspor
def test_aman_sel_injeksi_rumus():
    from app.services.exporter import _aman_sel

    assert _aman_sel("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert _aman_sel("+cmd") == "'+cmd"
    assert _aman_sel("-1") == "'-1"
    assert _aman_sel("@import") == "'@import"
    assert _aman_sel("\tb") == "'\tb"
    assert _aman_sel("teks biasa") == "teks biasa"
    assert _aman_sel(123) == 123


# ---------------------------------------------------------------- limiter
def test_rate_limiter():
    from app.core.rate_limit import RateLimiter

    rl = RateLimiter(maks=3, detik=60, bersihkan_tiap=0)
    assert all(rl.boleh("a") for _ in range(3))
    assert not rl.boleh("a")
    assert rl.boleh("b")  # kunci lain tidak terpengaruh


def test_parse_html_tautan_relatif():
    """Situs OPD memakai href relatif — dulu semua tautan dibuang (0 item)."""
    from app.services.pipeline.crawler import parse_html

    html = '<a href="/berita/penting">Berita penting sekali untuk warga kabupaten</a>'
    assert parse_html(html, "Situs OPD").__len__() == 0  # tanpa basis: dibuang
    item = parse_html(html, "Situs OPD", "https://contoh.go.id/daftar")
    assert len(item) == 1 and item[0].tautan == "https://contoh.go.id/berita/penting"
