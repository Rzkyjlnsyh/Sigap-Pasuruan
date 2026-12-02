"""Tes pengaya media: parser OG, validasi gambar, guard SSRF — TANPA akses jaringan.

httpx.MockTransport menyimulasikan halaman berita & server gambar.
"""
from __future__ import annotations

import httpx
import pytest

from app.services import media_enrich
from app.services.media_enrich import meta_og

HTML_BERITA = """
<html><head>
  <meta property="og:image" content="https://media.contoh.id/foto.jpg">
  <meta property="og:description" content="Warga mengeluh jalan rusak sejak pekan lalu.">
  <meta property="og:title" content="Jalan Rusak di Bangil">
</head><body>isi</body></html>
"""
GAMBAR_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63fcffff3f0300050001ffc9c7330000000049454e44ae426082"
)


def test_meta_og_parser():
    meta = meta_og(HTML_BERITA)
    assert meta["og:image"] == "https://media.contoh.id/foto.jpg"
    assert "jalan rusak" in meta["og:description"]
    assert meta["og:title"] == "Jalan Rusak di Bangil"


def test_meta_og_tanpa_meta():
    assert meta_og("<html><head></head></html>") == {}


def test_guard_ssrf_fail_closed(monkeypatch):
    """DNS gagal → dianggap tak layak diambil (fail-closed, anti DNS-rebinding)."""
    monkeypatch.setattr(media_enrich.socket, "getaddrinfo",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("no dns")))
    assert media_enrich._host_eksternal("https://apa-pun.contoh.id/x") is False


def _ganti_client(monkeypatch, handler):
    """Ganti httpx.Client agar selalu memakai MockTransport (kwarg transport tidak dobel)."""
    asli = media_enrich.httpx.Client

    def pabrik(**kw):
        kw["transport"] = httpx.MockTransport(handler)
        return asli(**kw)

    monkeypatch.setattr(media_enrich.httpx, "Client", pabrik)


def test_perkaya_dengan_simulasi_http(monkeypatch, tmp_path):
    """Simulasi penuh: redirect Google → berita → gambar; tanpa jaringan nyata."""
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "news.google" in url:
            return httpx.Response(302, headers={"Location": "https://media.contoh.id/berita/1"})
        if url == "https://media.contoh.id/berita/1":
            return httpx.Response(200, text=HTML_BERITA)
        if url == "https://media.contoh.id/foto.jpg":
            return httpx.Response(200, content=GAMBAR_PNG, headers={"Content-Type": "image/png"})
        if url.startswith("http://169.254."):
            pytest.fail("SSRF: alamat internal tidak boleh diakses")
        return httpx.Response(404)

    _ganti_client(monkeypatch, handler)
    monkeypatch.setattr(media_enrich, "_DIR", tmp_path)
    # guard DNS asli fail-closed (domain palsu tak ter-resolve) → lewati cek DNS untuk host simulasi;
    # perilaku guard itu sendiri diuji terpisah di test_guard di bawah.
    monkeypatch.setattr(media_enrich, "_host_eksternal",
                        lambda url: not url.startswith("http://169.254."))

    hasil = media_enrich.perkaya_daftar([
        {"id": 1, "tautan": "https://news.google.com/rss/articles/abc"},
        {"id": 2, "tautan": "http://169.254.169.254/meta"},          # SSRF → ditolak
        {"id": 3, "tautan": "javascript:alert(1)"},                   # tak sah → ditolak
    ])
    assert hasil[1]["status"] == "ok"
    assert "jalan rusak" in hasil[1]["deskripsi"]
    assert hasil[1]["gambar_berkas"] and (tmp_path / hasil[1]["gambar_berkas"].replace("\\", "/").split("/")[-1]).exists()
    assert hasil[2]["status"] == "gagal" and "tak sah" in hasil[2]["pesan"]
    assert hasil[3]["status"] == "gagal"
    # url_asli mengikuti redirect google → media asli
    assert hasil[1]["url_asli"] == "https://media.contoh.id/berita/1"


def test_gambar_bukan_image_ditolak(monkeypatch, tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>HTML diperankan sebagai gambar</html>",
                              headers={"Content-Type": "text/html"})
    _ganti_client(monkeypatch, handler)
    monkeypatch.setattr(media_enrich, "_DIR", tmp_path)
    monkeypatch.setattr(media_enrich, "_host_eksternal", lambda url: True)
    hasil = media_enrich.perkaya_daftar([{"id": 9, "tautan": "https://media.contoh.id/berita"}])
    assert hasil[9]["status"] == "ok" and hasil[9]["gambar_berkas"] == ""  # meta ok, gambar ditolak
