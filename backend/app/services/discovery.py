"""Penemuan akun sosmed resmi dari situs web OPD (`temukan`).

Port dari `sigap_sosmed.py temukan` dengan perbaikan:
  * httpx (timeout, batas ukuran) — bukan urllib;
  * guard SSRF sama dengan crawler;
  * tautan yang muncul di >3 situs dianggap templat portal (akun Pemkab), bukan akun OPD itu;
  * TANPA pengecualian TLS (repo lama melonggarkan verifikasi untuk *.go.id — dihapus:
    situs dengan sertifikat rusak dilewati dengan catatan, bukan dibajak koneksinya).
"""
from __future__ import annotations

import logging
import re
import socket
from collections import Counter
from html import unescape
from ipaddress import ip_address, ip_network

import httpx

from app.core.security import url_aman
from app.db import now_utc
from app.models import AkunSosmed, Opd
from app.services.social_monitor import normal_username, urai_alamat

log = logging.getLogger("sigap.discovery")

_JARINGAN_BLOKIR = [
    ip_network(n) for n in (
        "127.0.0.0/8", "::1/128", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
        "169.254.0.0/16", "0.0.0.0/8", "100.64.0.0/10", "fe80::/10", "fc00::/7",
    )
]

_UA = "SIGAP-Pasuruan/2.0 (penemuan akun resmi; kontak: diskominfo@pasuruankab.go.id)"
_JEDA_DETIK = 2.0  # sopan ke situs pemda (portal pemda pernah menolak akses terlalu cepat)


def _host_eksternal(url: str) -> bool:
    from urllib.parse import urlparse

    host = urlparse(url).hostname or ""
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    return not any(ip_address(i[4][0]) in net for i in infos for net in _JARINGAN_BLOKIR)


def _tautan_sosmed(html: str) -> set[tuple[str, str, str]]:
    """Ekstrak tautan sosmed unik dari satu halaman → {(platform, username, url)}."""
    hasil: set[tuple[str, str, str]] = set()
    for href in re.findall(r"href=[\"']([^\"']+)[\"']", html):
        a = urai_alamat(unescape(href))
        if a:
            hasil.add((a[0], normal_username(a[0], a[1]), a[2]))
    return hasil


def temukan(s, klien_id: int) -> int:
    """Kunjungi situs resmi tiap OPD aktif, kumpulkan tautan sosmed, simpan akun baru.

    Tautan yang muncul di >3 situs = templat portal → dipetakan ke OPD Pemkab (bukan tiap OPD).
    Kembalikan jumlah akun baru yang ditambahkan.
    """
    temuan: dict[int, set[tuple[str, str, str]]] = {}
    with httpx.Client(timeout=25.0, follow_redirects=True,
                      headers={"User-Agent": _UA, "Accept-Language": "id-ID,id;q=0.9"}) as klien:
        for o in (
            s.query(Opd)
            .filter(Opd.klien_id == klien_id, Opd.aktif.is_(True), Opd.situs.like("http%"))
            .all()
        ):
            if not url_aman(o.situs) or not _host_eksternal(o.situs):
                log.warning("situs %s dilewati (URL tak sah / internal)", o.nama)
                continue
            try:
                r = klien.get(o.situs)
                if r.status_code != 200 or len(r.content) > 1_500_000:
                    log.info("situs %s HTTP %s", o.nama, r.status_code)
                    continue
                temuan[o.id] = _tautan_sosmed(r.text)
                log.info("%-48s %d tautan sosmed", o.nama[:48], len(temuan[o.id]))
            except httpx.HTTPError as e:
                log.info("situs gagal %s: %s", o.nama, str(e)[:60])
            import time

            time.sleep(_JEDA_DETIK)

    frekuensi = Counter(a for t in temuan.values() for a in t)
    jenis_pemkab = {r.id for r in s.query(Opd).filter_by(klien_id=klien_id, jenis="Pemkab").all()}

    def pemilik_templat(akun: tuple[str, str, str]) -> int | None:
        """OPD pemilik tautan templat: OPD Pemkab bila ada, selain itu None (tanpa OPD)."""
        muat = [oid for oid, t in temuan.items() if akun in t]
        return next((oid for oid in muat if oid in jenis_pemkab), None)

    now = now_utc()
    baru = 0
    for opd_id, akun_set in temuan.items():
        for a in akun_set:
            pemilik = pemilik_templat(a) if frekuensi[a] > 3 else opd_id
            if s.query(AkunSosmed).filter_by(klien_id=klien_id, platform=a[0], username=a[1]).first():
                continue
            s.add(AkunSosmed(
                klien_id=klien_id, opd_id=pemilik, platform=a[0], username=a[1], url=a[2],
                aktif=True,
                asal=("templat situs (pemilik belum jelas)" if pemilik is None
                      else "templat situs, dicocokkan ke OPD" if frekuensi[a] > 3
                      else "tautan di situs resmi OPD"),
                dibuat_oleh="penemu-otomatis", dibuat=now,
            ))
            baru += 1
    s.commit()
    return baru
