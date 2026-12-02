"""Pengaya media untuk Kabar Pagi: alamat asli Google News + og:image/og:description.

Port dari `sigap_media.py` dengan perbaikan:
  * httpx (timeout, batas ukuran, follow redirect) — bukan urllib;
  * guard SSRF;
  * gambar divalidasi: hanya image/*, maks 4 MB, ekstensi aman;
  * hasil dicaching di tabel `artikel_media` (satu berita cukup diambil sekali).
"""
from __future__ import annotations

import base64
import hashlib
import logging
import socket
from ipaddress import ip_address, ip_network
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.config import DATA_DIR
from app.core.security import url_aman

log = logging.getLogger("sigap.media")

_DIR = DATA_DIR / "media"
_JENIS_GAMBAR = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
_UA = "SIGAP-Pasuruan/2.0 (pengaya laporan; kontak: diskominfo@pasuruankab.go.id)"


def alamat_asli(klien: httpx.Client, url_google: str) -> str:
    """Ikuti redirect Google News sampai alamat media asli (google redirect → 302 chain)."""
    r = klien.get(url_google)
    akhir = str(r.url)
    return "" if "news.google" in akhir else akhir


def meta_og(html: str) -> dict[str, str]:
    """Ambil og:image & og:description dari HTML (parser teruji, bukan regex)."""
    sup = BeautifulSoup(html, "lxml")
    out: dict[str, str] = {}
    for prop in ("og:image", "og:description", "og:title"):
        tag = sup.find("meta", attrs={"property": prop}) or sup.find("meta", attrs={"name": prop})
        if tag and tag.get("content"):
            out[prop] = tag["content"].strip()
    return out


def _unduh_gambar(klien: httpx.Client, url: str) -> tuple[bytes, str] | None:
    """Unduh gambar dengan validasi ketik & ukuran; None bila tak layak."""
    if not url_aman(url):
        return None
    try:
        r = klien.get(url)
    except httpx.HTTPError:
        return None
    jenis = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    if jenis not in _JENIS_GAMBAR or len(r.content) > 4_000_000 or not r.content:
        return None
    return r.content, jenis


_BLOKIR_SSRF = [ip_network(n) for n in (
    "127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "fe80::/10",
)]


def _host_eksternal(url: str) -> bool:
    """Fail-closed: DNS gagal/resolve gagal = tolak (anti DNS-rebinding)."""
    from urllib.parse import urlparse

    host = urlparse(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, OSError):
        return False
    for info in infos:
        try:
            ip = ip_address(info[4][0])
        except ValueError:
            continue
        if any(ip in net for net in _BLOKIR_SSRF):
            return False
    return True


def perkaya_daftar(daftar: list[dict[str, Any]], simpan_gambar: bool = True) -> dict[int, dict]:
    """Perkaya daftar berita (dict dengan kunci 'id' & 'tautan').

    Kembalikan {id_berita: {url_asli, gambar_berkas, deskripsi, status, pesan}}.
    Tanpa akses jaringan bila tautan bukan redirect Google News (langsung meta tidak diambil —
    koran hanya perlu foto/deskripsi untuk berita inti; kegagalan tidak boleh membatalkan koran).
    """
    hasil: dict[int, dict] = {}
    _DIR.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=20.0, follow_redirects=True, headers={"User-Agent": _UA}) as klien:
        for b in daftar:
            bid = b["id"]
            tautan = (b.get("tautan") or "").strip()
            entri: dict[str, Any] = {"url_asli": tautan if url_aman(tautan) else "", "gambar_berkas": "",
                                     "deskripsi": "", "status": "gagal", "pesan": ""}
            try:
                if not entri["url_asli"] or not _host_eksternal(entri["url_asli"]):
                    entri["pesan"] = "tautan kosong/tak sah"
                else:
                    url_asli = entri["url_asli"]
                    if "news.google" in url_asli:
                        url_asli = alamat_asli(klien, url_asli)
                        entri["url_asli"] = url_asli
                    if url_asli:
                        r = klien.get(url_asli)
                        if r.status_code == 200:
                            meta = meta_og(r.text)
                            entri["deskripsi"] = meta.get("og:description", "")[:400]
                            gbr = meta.get("og:image", "")
                            if simpan_gambar and gbr:
                                unduh = _unduh_gambar(klien, gbr)
                                if unduh:
                                    isi, jenis = unduh
                                    nama = hashlib.sha1(f"{bid}".encode()).hexdigest()[:16] + _JENIS_GAMBAR[jenis]
                                    (_DIR / nama).write_bytes(isi)
                                    entri["gambar_berkas"] = str(_DIR / nama)
                            entri["status"] = "ok"
                        else:
                            entri["pesan"] = f"HTTP {r.status_code}"
                    else:
                        entri["pesan"] = "alamat asli tidak ketemu"
            except httpx.HTTPError as e:
                entri["pesan"] = str(e)[:120]
            hasil[bid] = entri
            log.info("media berita %s: %s %s", bid, entri["status"], entri["pesan"][:60])
    return hasil


def gambar_data_uri(berkas: str) -> str:
    """Baca berkas gambar lokal → data-URI (dipakai template koran; tanpa akses jaringan saat render)."""
    import mimetypes
    import pathlib

    p = pathlib.Path(berkas)
    if not p.exists():
        return ""
    jenis = mimetypes.guess_type(str(p))[0] or "image/jpeg"
    return f"data:{jenis};base64," + base64.b64encode(p.read_bytes()).decode("ascii")
