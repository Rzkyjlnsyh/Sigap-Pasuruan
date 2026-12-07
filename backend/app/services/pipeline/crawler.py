"""Crawler sumber berita: RSS (feedparser) + HTML portal (BeautifulSoup).

Perbaiki dari repo lama:
  * httpx dengan retry & timeout (menggantikan subprocess curl);
  * parser RSS/HTML teruji (menggantikan regex XML/HTML manual — perbaiki B8);
  * guard SSRF: host yang resolve ke jaringan internal ditolak;
  * jeda antar sumber + UA sopan (menghormati portal pemda).
"""
from __future__ import annotations

import logging
import re
import socket
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from ipaddress import ip_address, ip_network
from urllib.parse import quote, urljoin

import feedparser
import httpx
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session as OrmSession

from app.core.security import url_aman
from app.db import WIB
from app.models import Sumber

log = logging.getLogger("sigap.crawler")

UA = "SIGAP-Pasuruan/2.0 (monitoring isu publik; kontak: diskominfo@pasuruankab.go.id)"
MAKS_BYTE = 10_000_000

_JARINGAN_BLOKIR = [
    ip_network(n)
    for n in (
        "127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
        "169.254.0.0/16", "0.0.0.0/8", "100.64.0.0/10", "fe80::/10", "fc00::/7",
    )
]


def _host_eksternal(url: str) -> bool:
    """True bila host publik (guard SSRF)."""
    from urllib.parse import urlparse

    host = urlparse(url).hostname or ""
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        try:
            ip = ip_address(info[4][0])
        except ValueError:
            continue
        if any(ip in net for net in _JARINGAN_BLOKIR):
            return False
    return True


@dataclass
class ItemMentah:
    judul: str
    tautan: str
    terbit: str = ""            # ISO-8601 atau teks asli
    sumber_asli: str = ""
    ringkas: str = ""
    feed: str = ""
    kategori_asli: str = ""
    wajib: bool = False         # True: terbitan website OPD sendiri — tak perlu cocok kata kunci


@dataclass
class HasilPanen:
    items: list[ItemMentah] = field(default_factory=list)
    kode: str = "000"
    galat: str | None = None


def _http_get(klien: httpx.Client, url: str) -> httpx.Response:
    return klien.get(
        url,
        headers={"User-Agent": UA, "Accept-Language": "id-ID,id;q=0.9,en;q=0.6"},
        follow_redirects=True,
    )


def tarik_sumber(sumber: Sumber, jeda_detik: float = 1.0) -> HasilPanen:
    """Ambil satu sumber (RSS/HTML) → daftar item mentah."""
    if not url_aman(sumber.url):
        return HasilPanen(kode="000", galat="URL tidak sah")
    if not _host_eksternal(sumber.url):
        return HasilPanen(kode="000", galat="host internal diblokir (SSRF guard)")

    hasil = HasilPanen()
    try:
        with httpx.Client(timeout=httpx.Timeout(40.0, connect=10.0)) as klien:
            # satu retry eksponensial untuk kegagalan transien
            for percobaan in (1, 2):
                try:
                    r = _http_get(klien, sumber.url)
                    break
                except (httpx.TransportError, httpx.TimeoutException):
                    if percobaan == 2:
                        raise
                    time.sleep(min(2.0 * percobaan, 4.0))
        hasil.kode = str(r.status_code)
        if r.status_code != 200:
            return HasilPanen(kode=str(r.status_code), galat=f"HTTP {r.status_code}")
        if len(r.content) > MAKS_BYTE:
            return HasilPanen(kode=str(r.status_code), galat="respons melebihi batas ukuran")
        if sumber.jenis == "rss":
            hasil.items = parse_rss(r.text, sumber.nama)
        else:
            hasil.items = parse_html(r.text, sumber.nama, str(r.url))
    except (httpx.HTTPError, ValueError) as e:
        hasil.galat = str(e)[:160]
    finally:
        time.sleep(max(0.0, jeda_detik))
    return hasil


def parse_rss(teks: str, nama_feed: str) -> list[ItemMentah]:
    """Umpan RSS/Atom via feedparser."""
    dp = feedparser.parse(teks)
    if dp.bozo and not dp.entries:
        raise ValueError(f"RSS tidak terbaca: {getattr(dp, 'bozo_exception', 'unknown')}")
    out: list[ItemMentah] = []
    for e in dp.entries:
        judul = (e.get("title") or "").strip()
        if not judul:
            continue
        terbit = ""
        for kunci in ("published", "updated"):
            v = e.get(kunci)
            if v:
                try:
                    terbit = parsedate_to_datetime(v).astimezone(WIB).isoformat()
                    break
                except (TypeError, ValueError):
                    terbit = str(v)
                    break
        ringkas = re.sub(r"<[^>]+>", " ", e.get("summary") or e.get("description") or "")
        out.append(
            ItemMentah(
                judul=judul,
                tautan=(e.get("link") or "").strip(),
                terbit=terbit,
                sumber_asli=(e.get("source", {}) or {}).get("title", "") if isinstance(e.get("source"), dict) else "",
                ringkas=re.sub(r"\s+", " ", ringkas).strip()[:400],
                feed=nama_feed,
            )
        )
    return out


_BULAN_RE = r"(Januari|Februari|Maret|April|Mei|Juni|Juli|Agustus|September|Oktober|November|Desember)"
_BULAN_ANGKA = {
    "Januari": 1, "Februari": 2, "Maret": 3, "April": 4, "Mei": 5, "Juni": 6,
    "Juli": 7, "Agustus": 8, "September": 9, "Oktober": 10, "November": 11, "Desember": 12,
}


def parse_html(teks: str, nama: str, basis: str = "") -> list[ItemMentah]:
    """Halaman daftar berita portal (semua <a> berisi teks panjang + tanggal sekitarnya).

    `basis` = URL halaman asal; tautan relatif (`/berita/x`) dilengkapkan terhadapnya.
    """
    sup = BeautifulSoup(teks, "lxml")
    out: list[ItemMentah] = []
    dilihat: set[str] = set()
    for a in sup.find_all("a", href=True):
        judul = a.get_text(" ", strip=True)
        href = a["href"].strip()
        href = urljoin(basis, href) if basis else href
        if len(judul) < 25 or not href.startswith("http"):
            continue
        if judul in dilihat:
            continue
        dilihat.add(judul)
        # tanggal: cari teks tanggal di sekitar tautan
        segmen = " ".join(str(x) for x in a.parent.stripped_strings)[:400] if a.parent else ""
        m = re.search(rf"(\d{{1,2}})\s+{_BULAN_RE}\s+(20\d\d)", segmen)
        terbit = ""
        if m:
            try:
                d = datetime(int(m.group(3)), _BULAN_ANGKA[m.group(2)], int(m.group(1)), tzinfo=WIB)
                terbit = d.isoformat()
            except ValueError:
                pass
        out.append(ItemMentah(judul=judul, tautan=href, terbit=terbit, sumber_asli=nama, feed=nama))
    return out


def url_kata_kunci(kata: str) -> str:
    """Kata kunci → umpan Google News."""
    q = f'"{kata}"' if " " in kata.strip() else kata.strip()
    return f"https://news.google.com/rss/search?q={quote(q)}&hl=id&gl=ID&ceid=ID:id"


def jatuh_tempo(terakhir: datetime | None, interval_jam: int, toleransi_menit: int, kini: datetime | None = None) -> bool:
    """Sumber perlu ditarik bila belum pernah atau sudah lewat interval (dengan toleransi)."""
    if terakhir is None:
        return True
    kini = kini or datetime.now(WIB).replace(tzinfo=None)
    return kini - terakhir >= timedelta(hours=float(interval_jam or 0)) - timedelta(minutes=float(toleransi_menit or 0))


def kata_kunci_aktif(s: OrmSession) -> dict[int, list[str]]:
    """{klien_id: [kata]} untuk klien aktif."""
    from sqlalchemy import select

    from app.models import KataKunci, Klien

    rows = s.execute(
        select(KataKunci.klien_id, KataKunci.kata)
        .join(Klien, Klien.id == KataKunci.klien_id)
        .where(KataKunci.aktif.is_(True), KataKunci.dikecualikan.is_(False), Klien.aktif.is_(True))
        .order_by(KataKunci.id)
    ).all()
    out: dict[int, list[str]] = {}
    for kid, kata in rows:
        out.setdefault(kid, []).append(kata)
    return out


def sinkron_sumber_kata_kunci(s: OrmSession) -> int:
    """Setiap kata kunci aktif (semua klien) = satu umpan Google News di tabel sumber."""
    kata = sorted({k for daftar in kata_kunci_aktif(s).values() for k in daftar})
    ada = {r.nama: r for r in s.query(Sumber).filter(Sumber.catatan == "kata_kunci").all()}
    mau = {f"Kata kunci · {k}": k for k in kata}
    for nama in mau:
        if nama not in ada:
            s.add(Sumber(jenis="rss", nama=nama, url=url_kata_kunci(mau[nama]), aktif=True, interval_jam=6, catatan="kata_kunci"))
    for nama, row in ada.items():
        if nama not in mau:
            s.delete(row)
    s.commit()
    return len(mau)
