"""Pantau website resmi OPD: status situs + terbitan terbaru masuk alur berita.

Sebagian besar situs `*.pasuruankab.go.id` memakai CMS yang sama tanpa RSS:
halaman `/berita` berisi tautan artikel. Yang WordPress dibaca dari `/feed/`.
Hanya halaman publik yang dibaca; gerbang SSRF (`url_aman`, host eksternal) dan
UA sopan tetap dipakai seperti crawler sumber berita.

Port dari `scripts/sigap_situs.py` repo lama dengan perubahan:
  * HTTP lewat httpx (bukan subprocess curl) + retry;
  * parser tautan/tanggal memakai BeautifulSoup;
  * status disimpan di tabel `situs_pantau` (per website, bukan per OPD);
  * penulisan status per baris di-commit bertahap → aman bila proses berhenti.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session as OrmSession

from app.core.security import url_aman
from app.db import now_utc
from app.models import Artikel, ArtikelKlien, Opd, OpdSitus, SitusPantau
from app.services.pipeline.crawler import UA, ItemMentah, _host_eksternal
from app.services.settings import ambang

log = logging.getLogger("sigap.situs")

PREFIX_FEED = "Situs OPD · "
_KUNCI = threading.Lock()

_BULAN = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "mei": 5, "may": 5, "jun": 6, "jul": 7,
    "agu": 8, "agt": 8, "aug": 8, "sep": 9, "okt": 10, "oct": 10, "nov": 11,
    "des": 12, "dec": 12,
}
_POLA_TGL = re.compile(
    r"\b(\d{1,2})[\s-]+(jan|feb|mar|apr|mei|may|jun|jul|agu|agt|aug|sep|okt|oct|nov|des|dec)[a-z]*\.?,?[\s-]+(20\d\d)\b"
    r"|\b(20\d\d)-(\d\d)-(\d\d)\b",
    re.I,
)
# Jalur artikel khas CMS pemda: /isiberita/<slug>, /berita/<slug>, /slug, /YYYY/MM/<slug>
_POLA_ISI = re.compile(
    r"/(isiberita|isiartikel|berita|artikel|blog|post|news)/[a-z0-9][^/?#]{8,}/?$"
    r"|/blogs/[^/]+/[^/?#]{8,}/?$"
    r"|/20\d\d/\d\d/[^/?#]{8,}/?$",
    re.I,
)
_LEWATI_JUDUL = re.compile(r"^(baca|selengkapnya|read more|lihat|beranda|home)\b", re.I)


@dataclass
class HasilSitus:
    status: str = "belum_dicek"      # aktif | tanpa_berita | galat | tidak_terjangkau | dialihkan
    http: int = 0
    tls_sah: bool | None = True
    pesan: str = ""
    item: list[dict[str, str]] = field(default_factory=list)


def _tanggal(teks: str) -> str:
    m = _POLA_TGL.search(teks)
    if not m:
        return ""
    if m.group(4):
        return f"{m.group(4)}-{m.group(5)}-{m.group(6)}"
    bulan = _BULAN.get(m.group(2)[:3].lower())
    if not bulan:
        return ""
    return f"{m.group(3)}-{bulan:02d}-{int(m.group(1)):02d}"


def _ambil(url: str) -> tuple[int, str, bool]:
    """(kode, html, tls_sah). Sertifikat tidak sah dicatat lalu dibaca tanpa verifikasi.

    Hanya untuk host publik `*.go.id`/`*.info`; gerbang SSRF tetap berlaku.
    """
    if not url_aman(url) or not _host_eksternal(url):
        raise ValueError("URL tidak sah / host internal")
    kepala = {"User-Agent": UA, "Accept-Language": "id-ID,id;q=0.9,en;q=0.6"}
    with httpx.Client(timeout=httpx.Timeout(30.0, connect=8.0), follow_redirects=True) as k:
        try:
            r = k.get(url, headers=kepala)
            return r.status_code, r.text, True
        except httpx.TransportError as e:
            if "CERTIFICATE" not in str(e).upper():
                raise
        host = (urlparse(url).hostname or "").lower()
        if host.endswith(".go.id") or host.endswith(".info"):
            r = k.get(url, headers=kepala, verify=False)
            return r.status_code, r.text, False
        raise


def urai_daftar(html: str, dasar: str) -> list[dict[str, str]]:
    """Dari HTML daftar berita → [{judul, tautan, tanggal}]."""
    host = (urlparse(dasar).hostname or "").lower()
    sup = BeautifulSoup(html, "lxml")
    for tag in sup(["script", "style"]):
        tag.decompose()
    hasil: dict[str, dict[str, str]] = {}
    for a in sup.find_all("a", href=True):
        url = urljoin(dasar, a["href"].strip())
        p = urlparse(url)
        if (p.hostname or "").lower() != host or not _POLA_ISI.search(p.path):
            continue
        judul = " ".join(a.get_text(" ", strip=True).split())
        if len(judul) < 15 or _LEWATI_JUDUL.match(judul):
            slug = p.path.rstrip("/").rsplit("/", 1)[-1]
            judul = re.sub(r"[-_]+", " ", slug).strip().capitalize()
        if len(judul) < 15:
            continue
        sekitar = ""
        if a.parent is not None:
            sekitar = " ".join(str(x) for x in a.parent.stripped_strings)[:400]
        tgl = _tanggal(judul) or _tanggal(sekitar)
        lama = hasil.get(url)
        if lama is None or len(judul) > len(lama["judul"]):
            hasil[url] = {"judul": judul, "tautan": url, "tanggal": tgl or (lama or {}).get("tanggal", "")}
    return list(hasil.values())


def urai_rss(x: str) -> list[dict[str, str]]:
    hasil: list[dict[str, str]] = []
    for blok in re.findall(r"<item\b.*?</item>", x, re.S):
        j = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", blok, re.S)
        t = re.search(r"<link>(.*?)</link>", blok, re.S)
        d = re.search(r"<pubDate>(.*?)</pubDate>", blok, re.S)
        if j and t:
            hasil.append({
                "judul": j.group(1).strip(),
                "tautan": t.group(1).strip(),
                "tanggal": _tanggal(d.group(1)) if d else "",
            })
    return hasil


def baca_situs(situs: str, nama_opd: str = "") -> HasilSitus:
    """Baca satu website OPD: status + daftar terbitan."""
    dasar = situs if situs.endswith("/") else situs + "/"
    try:
        kode, html, tls = _ambil(dasar)
    except Exception as e:  # jaringan, DNS, TLS, SSRF
        return HasilSitus(status="tidak_terjangkau", http=0, tls_sah=None,
                          pesan=str(e)[:150])
    if not 200 <= kode < 400:
        return HasilSitus(status="galat", http=kode, tls_sah=tls, pesan=f"HTTP {kode}")

    sup = BeautifulSoup(html, "lxml")
    judul_halaman = (sup.title.get_text(" ", strip=True) if sup.title else "").lower()
    if "komunikasi dan informatika" in judul_halaman and "komunikasi" not in nama_opd.lower():
        return HasilSitus(status="dialihkan", http=kode, tls_sah=tls,
                          pesan="Alamat menampilkan situs Diskominfo, bukan situs OPD ini")

    item: list[dict[str, str]] = []
    if "wp-content" in html:
        try:
            kode_feed, feed, _ = _ambil(dasar + "feed/")
            if kode_feed == 200:
                item = urai_rss(feed)
        except Exception:
            item = []
    for jalur in ("berita", "blogs/informasi"):
        if item:
            break
        try:
            kode2, halaman, _ = _ambil(dasar + jalur)
            if kode2 == 200:
                item = urai_daftar(halaman, dasar)
                if item:
                    break
        except Exception as e:
            log.debug("situs %s jalur %s gagal: %s", situs, jalur, str(e)[:120])
            continue
    if not any(i["tanggal"] for i in item):
        item = urai_daftar(html, dasar) or item

    # Tanggal kosong: baca halaman artikelnya (maks 3, hemat waktu)
    for i in [x for x in item if not x["tanggal"]][:3]:
        try:
            kode3, halaman, _ = _ambil(i["tautan"])
            if kode3 == 200:
                teks = " ".join(BeautifulSoup(halaman, "lxml").get_text(" ").split())
                i["tanggal"] = _tanggal(teks[:4000])
        except Exception:
            pass

    status = "aktif" if item else "tanpa_berita"
    return HasilSitus(
        status=status, http=kode, tls_sah=tls,
        pesan="" if item else "Situs terbuka, daftar berita tidak terbaca",
        item=item,
    )


def simpan_status(s: OrmSession, pantau: SitusPantau, hasil: HasilSitus) -> None:
    terbaru = max([i["tanggal"] for i in hasil.item if i["tanggal"]], default=None)
    pantau.status = hasil.status
    pantau.http = hasil.http
    pantau.tls_sah = bool(hasil.tls_sah) if hasil.tls_sah is not None else False
    pantau.terakhir_cek = now_utc()
    pantau.terbit_terakhir = terbaru
    pantau.jumlah_terbaca = len(hasil.item)
    pantau.pesan = hasil.pesan[:300]


def panen(s: OrmSession, paksa: bool = False, amb: dict[str, Any] | None = None) -> tuple[list[ItemMentah], str]:
    """Baca website OPD yang jatuh tempo. Kembalikan (item untuk alur berita, ringkasan)."""
    if not _KUNCI.acquire(blocking=False):
        return [], "Website OPD: dilewati (pembacaan lain masih berjalan)"
    try:
        return _panen(s, paksa=paksa, amb=amb)
    finally:
        _KUNCI.release()


def _panen(s: OrmSession, paksa: bool, amb: dict[str, Any] | None) -> tuple[list[ItemMentah], str]:
    amb = amb or ambang(s)
    jarak = timedelta(hours=float(amb.get("situs_interval_jam", 11)))
    batas_tgl = (now_utc() - timedelta(days=int(amb.get("situs_hari", 60)))).date().isoformat()
    jeda = float(amb.get("situs_jeda_detik", 1.0))
    # Batas per siklus: banyak situs x timeout tidak boleh membuat satu siklus pipeline menggantung.
    # Yang belum kebagian (terakhir_cek paling lama / belum pernah) didahulukan pada siklus berikutnya.
    maks = max(1, int(amb.get("situs_maks_per_siklus", 15)))

    baris = (
        s.query(OpdSitus, SitusPantau, Opd)
        .join(SitusPantau, SitusPantau.opd_situs_id == OpdSitus.id)
        .join(Opd, Opd.id == OpdSitus.opd_id)
        .filter(OpdSitus.aktif.is_(True), OpdSitus.dikecualikan.is_(False), Opd.aktif.is_(True))
        .order_by(SitusPantau.terakhir_cek.is_(None).desc(), SitusPantau.terakhir_cek, Opd.nama)
        .limit(maks)
        .all()
    )
    item: list[ItemMentah] = []
    dibaca = gagal = 0
    for situs, pantau, opd in baris:
        if not paksa and pantau.terakhir_cek and (now_utc() - pantau.terakhir_cek) < jarak:
            continue
        hasil = baca_situs(situs.url, opd.nama)
        simpan_status(s, pantau, hasil)
        s.commit()          # commit per situs: proses panjang tetap menyimpan progres
        dibaca += 1
        gagal += hasil.status in ("galat", "tidak_terjangkau", "dialihkan")
        # Portal Pemkab sudah jadi Sumber tersendiri; di sini cukup statusnya
        if opd.jenis != "Pemkab":
            for i in hasil.item:
                if i["tanggal"] and batas_tgl <= i["tanggal"] <= now_utc().date().isoformat():
                    item.append(ItemMentah(
                        judul=i["judul"], tautan=i["tautan"], terbit=i["tanggal"],
                        sumber_asli=opd.nama, feed=PREFIX_FEED + opd.nama, wajib=True,
                    ))
        if jeda:
            time.sleep(jeda)
    ringkas = f"Website OPD: {dibaca} dibaca, {gagal} bermasalah, {len(item)} terbitan baru-baru ini"
    log.info(ringkas)
    return item, ringkas


def ikat_klien(s: OrmSession) -> int:
    """Terbitan website OPD otomatis milik klien pemilik OPD tersebut."""
    n = 0
    sudah = {(p.artikel_id, p.klien_id) for p in s.query(ArtikelKlien).all()}
    for (artikel_id, klien_id) in s.execute(
        Artikel.__table__.select()
        .with_only_columns(Artikel.id, Opd.klien_id)
        .join(Opd, Artikel.feed == (PREFIX_FEED + Opd.nama))
    ).all():
        if (artikel_id, klien_id) in sudah:
            continue
        s.add(ArtikelKlien(artikel_id=artikel_id, klien_id=klien_id, kata_kunci="website resmi OPD"))
        sudah.add((artikel_id, klien_id))
        n += 1
    if n:
        s.commit()
    return n


def daftar(s: OrmSession, klien_id: int) -> dict[str, Any]:
    """Ringkasan untuk panel Sumber: status tiap website OPD."""
    baris = []
    for situs, pantau, opd in (
        s.query(OpdSitus, SitusPantau, Opd)
        .join(SitusPantau, SitusPantau.opd_situs_id == OpdSitus.id)
        .join(Opd, Opd.id == OpdSitus.opd_id)
        .filter(Opd.klien_id == klien_id, Opd.aktif.is_(True))
        .order_by(Opd.jenis, Opd.nama)
        .all()
    ):
        jumlah_berita = (
            s.query(Artikel.id).filter(Artikel.feed == PREFIX_FEED + opd.nama).count()
        )
        baris.append({
            "opd": opd.nama, "jenis": opd.jenis, "situs_id": situs.id, "opd_id": opd.id,
            "nama": situs.nama, "url": situs.url, "aktif": situs.aktif,
            "dikecualikan": bool(situs.dikecualikan), "catatan_moderasi": situs.catatan_moderasi or "",
            "status": pantau.status, "http": pantau.http, "tls_sah": pantau.tls_sah,
            "terakhir_cek": pantau.terakhir_cek.isoformat() if pantau.terakhir_cek else None,
            "terbit_terakhir": pantau.terbit_terakhir,
            "jumlah_terbaca": pantau.jumlah_terbaca, "pesan": pantau.pesan,
            "berita_masuk": jumlah_berita,
        })
    bermasalah = ("galat", "tidak_terjangkau", "dialihkan")
    return {
        "situs": baris,
        "jumlah_situs": len(baris),
        "aktif": sum(1 for b in baris if b["status"] == "aktif"),
        "bermasalah": sum(1 for b in baris if b["status"] in bermasalah),
        "belum_dicek": sum(1 for b in baris if b["status"] == "belum_dicek"),
        "berita_masuk": sum(b["berita_masuk"] for b in baris),
    }
