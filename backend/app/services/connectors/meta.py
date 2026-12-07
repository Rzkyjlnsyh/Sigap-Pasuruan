"""Konektor Meta Graph API resmi: Instagram Hashtag Search + Public Page posts (TANPA komentar).

Kredensial diambil terenkripsi dari Konsol Pemilik (services/integrasi.py).
Memakai cache hashtag ID agar hemat kuota Meta (maks 30 hashtag unik / 7 hari),
validasi tanggal WIB, anti-duplikat per (klien_id, platform, media_id), & lock anti-race.
"""
from __future__ import annotations

import logging
import re
import threading
from typing import Any

import httpx
from sqlalchemy.orm import Session as OrmSession

from app.db import now_utc
from app.models import KataKunci, Klien, Pengaturan, SyncRun
from app.services import integrasi
from app.services.classifier import muat_gazetteer
from app.services.connectors.base import ItemSosmed, parse_tanggal_wib, simpan_konten_sosmed
from app.services.pipeline.cleaner import kategori_untuk_klasifikasi

log = logging.getLogger("sigap.meta")
_KUNCI = threading.Lock()


def _kata_ke_tagar(kata: str) -> str:
    return re.sub(r"[^0-9a-z]", "", kata.strip().lower())


def _cari_id_tagar(s: OrmSession, klien_http: httpx.Client, ver: str, ig_id: str, token: str, tagar: str) -> str | None:
    kunci_cache = f"meta_ht_{tagar[:30]}"
    row = s.get(Pengaturan, kunci_cache)
    if row and row.nilai:
        return row.nilai
    r = klien_http.get(
        f"https://graph.facebook.com/{ver}/ig_hashtag_search",
        params={"user_id": ig_id, "q": tagar, "access_token": token},
    )
    if r.status_code != 200:
        return None
    data = r.json().get("data") or []
    if not data:
        return None
    hid = str(data[0].get("id") or "")
    if hid:
        s.add(Pengaturan(kunci=kunci_cache, nilai=hid, jenis="teks", kategori="cache", catatan=f"Cache hashtag #{tagar}", diperbarui=now_utc()))
        s.commit()
    return hid


def jalankan(s: OrmSession, klien_id: int | None = None, maks_tagar: int = 8) -> dict[str, Any]:
    """Tarik postingan Instagram Hashtag & Halaman Meta publik (tanpa komentar)."""
    kred = integrasi.meta_kredensial(s)
    if not (kred["token"] and kred["ig_user_id"]):
        return {"status": "dilewati", "pesan": "Meta Graph API belum dikonfigurasi di Konsol Pengelola."}
    if not _KUNCI.acquire(blocking=False):
        return {"status": "sibuk", "pesan": "penarikan Meta sedang berjalan"}

    run = SyncRun(mulai=now_utc(), sumber="meta-graph", status="jalan")
    s.add(run)
    s.commit()
    total_masuk = total_baru = total_gagal = 0
    try:
        q = s.query(Klien).filter(Klien.aktif.is_(True))
        if klien_id:
            q = q.filter(Klien.id == klien_id)
        kat = kategori_untuk_klasifikasi(s)
        gaz = muat_gazetteer()

        from app.services.konfig_klien import baca_konfig_crawler
        from app.services.settings import ambang

        amb = ambang(s)
        with httpx.Client(timeout=20.0) as kh:
            for klien in q.all():
                if not baca_konfig_crawler(klien, amb).get("meta_aktif", True):
                    continue
                kata_aktif = [
                    r.kata
                    for r in s.query(KataKunci)
                    .filter(
                        KataKunci.klien_id == klien.id,
                        KataKunci.aktif.is_(True),
                        KataKunci.dikecualikan.is_(False),
                    )
                    .order_by(KataKunci.id)
                    .limit(maks_tagar)
                    .all()
                ]
                for kata in kata_aktif:
                    tagar = _kata_ke_tagar(kata)
                    if len(tagar) < 3:
                        continue
                    try:
                        hid = _cari_id_tagar(s, kh, kred["versi"], kred["ig_user_id"], kred["token"], tagar)
                        if not hid:
                            continue
                        r = kh.get(
                            f"https://graph.facebook.com/{kred['versi']}/{hid}/recent_media",
                            params={
                                "user_id": kred["ig_user_id"],
                                "fields": "id,caption,media_type,permalink,timestamp,like_count,comments_count",
                                "limit": 25,
                                "access_token": kred["token"],
                            },
                        )
                        if r.status_code != 200:
                            total_gagal += 1
                            continue
                        for m in r.json().get("data") or []:
                            mid = str(m.get("id") or "")
                            if not mid:
                                continue
                            total_masuk += 1
                            dt, tgl = parse_tanggal_wib(m.get("timestamp"))
                            mtype = str(m.get("media_type") or "").lower()
                            jenis = "reel" if "video" in mtype else "foto"
                            item = ItemSosmed(
                                platform="instagram",
                                external_id=mid,
                                url=str(m.get("permalink") or ""),
                                akun=f"ig-{mid[-6:]}",
                                nama_tampil="",
                                jenis_akun="warga",
                                jenis_konten=jenis,
                                teks=str(m.get("caption") or ""),
                                tagar=f"#{tagar}",
                                waktu=dt,
                                tanggal=tgl,
                                suka=m.get("like_count"),
                                komentar=m.get("comments_count"),
                                sumber=f"meta-tagar:#{tagar}"[:80],
                            )
                            _, baru = simpan_konten_sosmed(s, klien.id, item, kat, gaz)
                            if baru:
                                total_baru += 1
                        s.commit()
                    except Exception as e:
                        total_gagal += 1
                        log.warning("meta hashtag #%s gagal: %s", tagar, e)

        run.selesai = now_utc()
        run.status = "sukses"
        run.jumlah_masuk = total_masuk
        run.jumlah_diterima = total_baru
        run.jumlah_gagal = total_gagal
        run.pesan = f"posting Meta baru: {total_baru} dari {total_masuk}"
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
