"""Konektor YouTube TANPA API Key: Video Biasa + YouTube Shorts berdasarkan kata kunci di judul.

Tidak mengambil komentar (hemat & cepat). Memakai pencarian publik YouTube (ytInitialData)
yang diurutkan terbaru, memvalidasi kecocokan judul terhadap kata kunci aktif tiap tenant,
memparsing tanggal terbit ke WIB, anti-duplikat per (klien_id, 'youtube', video_id), dan
memakai lock agar tidak terjadi race condition.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from typing import Any
from urllib.parse import quote_plus

import httpx
from sqlalchemy.orm import Session as OrmSession

from app.db import now_utc
from app.models import KataKunci, Klien, SyncRun
from app.services.classifier import cocok_kata_kunci, muat_gazetteer, norm
from app.services.connectors.base import (
    ItemSosmed,
    parse_angka_ringkas,
    parse_tanggal_wib,
    simpan_konten_sosmed,
)
from app.services.pipeline.cleaner import kategori_untuk_klasifikasi

log = logging.getLogger("sigap.youtube_pub")
_KUNCI = threading.Lock()

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
_YT_DATA_RE = re.compile(r"var\s+ytInitialData\s*=\s*(\{.*?\});</script>", re.S)


def _teks(obj: Any) -> str:
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        if "simpleText" in obj:
            return str(obj["simpleText"])
        if "runs" in obj and isinstance(obj["runs"], list):
            return "".join(str(x.get("text", "")) for x in obj["runs"] if isinstance(x, dict))
        if "content" in obj and isinstance(obj["content"], str):
            return obj["content"]
    return ""


def _kumpul_item(node: Any, hasil: list[dict[str, Any]]) -> None:
    """Telusuri pohon ytInitialData secara rekursif untuk videoRenderer & shortsLockupViewModel."""
    if isinstance(node, dict):
        if "videoRenderer" in node and isinstance(node["videoRenderer"], dict):
            v = node["videoRenderer"]
            vid = v.get("videoId")
            judul = _teks(v.get("title"))
            if vid and judul:
                durasi = _teks(v.get("lengthText"))
                is_short = durasi.startswith("0:") or "/shorts/" in json.dumps(v.get("navigationEndpoint", {}))
                hasil.append({
                    "video_id": str(vid),
                    "judul": judul,
                    "jenis": "short" if is_short else "video",
                    "url": f"https://www.youtube.com/shorts/{vid}" if is_short else f"https://www.youtube.com/watch?v={vid}",
                    "kanal": _teks(v.get("ownerText")) or _teks(v.get("longBylineText")),
                    "waktu_teks": _teks(v.get("publishedTimeText")),
                    "tayang_teks": _teks(v.get("viewCountText")),
                })
            return
        if "shortsLockupViewModel" in node and isinstance(node["shortsLockupViewModel"], dict):
            sh = node["shortsLockupViewModel"]
            vid = (
                sh.get("onTap", {})
                .get("innertubeCommand", {})
                .get("reelWatchEndpoint", {})
                .get("videoId")
            )
            overlay = sh.get("overlayMetadata", {})
            judul = _teks(overlay.get("primaryText")) or str(sh.get("accessibilityText") or "")
            if vid and judul:
                hasil.append({
                    "video_id": str(vid),
                    "judul": judul,
                    "jenis": "short",
                    "url": f"https://www.youtube.com/shorts/{vid}",
                    "kanal": "",
                    "waktu_teks": "",
                    "tayang_teks": _teks(overlay.get("secondaryText")),
                })
            return
        for val in node.values():
            _kumpul_item(val, hasil)
    elif isinstance(node, list):
        for el in node:
            _kumpul_item(el, hasil)


def cari_youtube_publik(kata: str, maks: int = 20) -> list[dict[str, Any]]:
    """Tarik daftar Video & Shorts terbaru untuk satu kata kunci tanpa API key."""
    # sp=CAI%253D = urutkan berdasarkan tanggal upload terbaru
    url = f"https://www.youtube.com/results?search_query={quote_plus(kata)}&sp=CAI%253D"
    headers = {
        "User-Agent": UA,
        "Accept-Language": "id-ID,id;q=0.9,en;q=0.5",
        "Cookie": "CONSENT=YES+1",
    }
    with httpx.Client(timeout=20.0, follow_redirects=True) as k:
        r = k.get(url, headers=headers)
    if r.status_code != 200:
        return []
    m = _YT_DATA_RE.search(r.text)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except json.JSONDecodeError:
        return []
    mentah: list[dict[str, Any]] = []
    _kumpul_item(data, mentah)
    unik: dict[str, dict[str, Any]] = {}
    for it in mentah:
        unik.setdefault(it["video_id"], it)
    return list(unik.values())[:maks]


def jalankan(s: OrmSession, klien_id: int | None = None, maks_kata: int | None = None, jeda_detik: float | None = None) -> dict[str, Any]:
    """Jalankan penarikan YouTube Video + Shorts tanpa API key untuk seluruh klien aktif."""
    if not _KUNCI.acquire(blocking=False):
        return {"status": "sibuk", "pesan": "penarikan YouTube sedang berjalan"}

    from app.services.konfig_klien import baca_konfig_crawler
    from app.services.settings import ambang

    amb = ambang(s)
    run = SyncRun(mulai=now_utc(), sumber="youtube-publik", status="jalan")
    s.add(run)
    s.commit()
    total_masuk = total_baru = total_gagal = 0
    try:
        q = s.query(Klien).filter(Klien.aktif.is_(True))
        if klien_id:
            q = q.filter(Klien.id == klien_id)
        kat = kategori_untuk_klasifikasi(s)
        gaz = muat_gazetteer()

        for klien in q.all():
            cfg_k = baca_konfig_crawler(klien, amb)
            if not cfg_k.get("youtube_aktif", True):
                continue
            batas_k = int(maks_kata if maks_kata is not None else cfg_k.get("youtube_maks_kata", 25))
            jeda_k = float(jeda_detik if jeda_detik is not None else cfg_k.get("youtube_jeda_detik", 2.0))
            daftar_kata = [
                r.kata
                for r in s.query(KataKunci)
                .filter(
                    KataKunci.klien_id == klien.id,
                    KataKunci.aktif.is_(True),
                    KataKunci.dikecualikan.is_(False),
                )
                .order_by(KataKunci.id)
                .limit(batas_k)
                .all()
            ]
            for idx, kata in enumerate(daftar_kata):
                if idx > 0 and jeda_k > 0:
                    time.sleep(jeda_k)
                try:
                    hasil = cari_youtube_publik(kata)
                except Exception as e:
                    total_gagal += 1
                    log.warning("youtube search gagal (%s): %s", kata, e)
                    continue
                for v in hasil:
                    # Hanya ambil video/shorts yang JUDULNYA cocok dengan kata kunci tenant
                    if not cocok_kata_kunci(norm(v["judul"]), kata):
                        continue
                    total_masuk += 1
                    dt, tgl = parse_tanggal_wib(v.get("waktu_teks"))
                    if dt is None:
                        dt = now_utc()
                        tgl = parse_tanggal_wib(dt)[1]
                    item = ItemSosmed(
                        platform="youtube",
                        external_id=v["video_id"],
                        url=v["url"],
                        akun=v["kanal"] or v["video_id"],
                        nama_tampil=v["kanal"] or "YouTube",
                        jenis_akun="warga",
                        jenis_konten=v["jenis"],
                        teks=v["judul"],
                        waktu=dt,
                        tanggal=tgl,
                        tayang=parse_angka_ringkas(v.get("tayang_teks")),
                        sumber=f"yt-cari:{kata}"[:80],
                    )
                    _, baru = simpan_konten_sosmed(s, klien.id, item, kat, gaz)
                    if baru:
                        total_baru += 1
                s.commit()

        run.selesai = now_utc()
        run.status = "sukses"
        run.jumlah_masuk = total_masuk
        run.jumlah_diterima = total_baru
        run.jumlah_gagal = total_gagal
        run.pesan = f"video/shorts baru: {total_baru} dari {total_masuk} cocok judul"
        s.commit()
        return {"status": "sukses", "masuk": total_masuk, "baru": total_baru, "gagal": total_gagal}
    except Exception as e:
        run.selesai = now_utc()
        run.status = "gagal"
        run.pesan = str(e)[:300]
        s.commit()
        raise
    finally:
        _KUNCI.release()
