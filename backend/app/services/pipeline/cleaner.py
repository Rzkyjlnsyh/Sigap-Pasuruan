"""Pembersihan item mentah: relevansi kata kunci, dedupe, klasifikasi awal, penyimpanan."""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from app.core.security import url_aman
from app.db import WIB, now_utc
from app.models import Artikel, ArtikelKlien, Mention
from app.services.classifier import cocok_kata_kunci, klasifikasi_leksikon, norm, tanpa_html
from app.services.llm import hash_teks
from app.services.pipeline.crawler import ItemMentah, kata_kunci_aktif

log = logging.getLogger("sigap.cleaner")


def bersihkan(
    mentah: list[ItemMentah],
    kategori: list[dict[str, Any]],
    amb: dict[str, Any],
    kata_kunci: dict[int, list[str]] | None = None,
) -> list[dict]:
    """Relevansi (cocok kata kunci klien mana pun) + dedupe + klasifikasi leksikon."""
    semua_kata = sorted({k for d in (kata_kunci or {}).values() for k in d}) or ["pasuruan"]
    bersih: list[dict] = []
    seen: set[str] = set()
    seen_awal: set[str] = set()
    for it in mentah:
        judul = (it.judul or "").strip()
        ringkas = tanpa_html(it.ringkas or "").strip()
        tautan = (it.tautan or "").strip()
        if tautan and not url_aman(tautan):
            tautan = ""  # javascript:/data: dinetralkan — tautan dirender sebagai href
        if not judul or len(judul) < 15:
            continue
        teks = norm(f"{judul} {ringkas}")
        if not it.wajib and not any(cocok_kata_kunci(teks, k) for k in semua_kata):
            continue
        kunci = norm(judul)[:80]
        if kunci in seen or kunci[:60] in seen_awal:
            continue
        seen.add(kunci)
        seen_awal.add(kunci[:60])

        tgl = parse_terbit(it.terbit)
        media = it.sumber_asli or it.feed or ""
        if "Google News" in (it.feed or "") and not it.sumber_asli:
            media = "Google News"
        k = klasifikasi_leksikon(judul, ringkas, it.kategori_asli, kategori, amb)
        k.update(
            judul=judul,
            ringkas=ringkas[:300],
            tautan=tautan,
            terbit=tgl,
            tanggal=tgl[:10] if tgl else "",
            media=media,
            feed=it.feed or "",
            kategori_asli=it.kategori_asli or "",
            hash_isi=hashlib.sha1(norm(judul).encode("utf-8")).hexdigest()[:20],
        )
        bersih.append(k)
    bersih.sort(key=lambda x: x["tanggal"] or "0000", reverse=True)
    return bersih


def parse_terbit(nilai: str) -> str:
    """Parse waktu terbit (RFC822/ISO/teks Indonesia) → ISO WIB, atau kosong."""
    if not nilai:
        return ""
    try:
        return datetime.fromisoformat(nilai).astimezone(WIB).isoformat(timespec="seconds")
    except ValueError:
        return ""


def simpan(s: OrmSession, bersih: list[dict], aktor: str = "pipeline") -> int:
    """Simpan artikel baru + mentions; item lama hanya diperbarui waktu lihatnya."""

    now = now_utc()
    baru = 0
    for b in bersih:
        r = None
        if b["tautan"]:
            r = s.execute(select(Artikel).where(Artikel.tautan == b["tautan"])).scalar_one_or_none()
        if r is None:
            r = s.execute(select(Artikel).where(Artikel.hash_isi == b["hash_isi"])).scalar_one_or_none()
        if r:
            r.terakhir_dilihat = now
            if b["ringkas"] and not r.ringkas:
                r.ringkas = b["ringkas"]
            continue
        terbit_db = None
        if b["terbit"]:
            try:
                terbit_db = datetime.fromisoformat(b["terbit"]).astimezone(WIB).replace(tzinfo=None)
            except ValueError:
                terbit_db = None
        a = Artikel(
            tautan=b["tautan"] or None,
            judul=b["judul"],
            ringkas=b["ringkas"],
            media=b["media"],
            feed=b["feed"],
            terbit=terbit_db,
            tanggal=b["tanggal"] or None,
            kategori_asli=b["kategori_asli"],
            hash_isi=b["hash_isi"],
            pertama_dilihat=now,
            terakhir_dilihat=now,
        )
        # Simpan bertitik-simpan: tautan sudah UNIQUE di DB. Dua pekerja (jadwal + manual)
        # bisa lolos cek-lalu-sisip bersamaan; tanpa penjagaan ini seluruh siklus gagal.
        try:
            with s.begin_nested():
                s.add(a)
                s.flush()
                s.add(
                    Mention(
                        artikel_id=a.id,
                        topik=b["topik"], opd=b["opd"], kode_kategori=b["kode_kategori"],
                        sentimen=b["sentimen"], sentimen_leksikon=b["sentimen_leksikon"],
                        skor_leksikon=b["skor_leksikon"], keyakinan=b["keyakinan"],
                        lokasi=b["lokasi"], presisi=b["presisi"], lokasi_bukti=b["lokasi_bukti"],
                        wilayah_jenis=b["wilayah_jenis"], fokus=b["fokus"],
                        diubah_oleh=aktor, diperbarui=now,
                    )
                )
        except IntegrityError:
            log.info("lewati duplikat saat simpan: %s", (b["tautan"] or b["judul"])[:120])
            continue
        baru += 1
    s.commit()
    return baru


def petakan_klien(s: OrmSession) -> int:
    """Ikat artikel ke klien yang kata kuncinya cocok (termasuk arsip lama)."""
    kk = kata_kunci_aktif(s)
    n = 0
    # Pramuat pasangan yang sudah ada: sebelumnya satu SELECT per (artikel x kata kunci cocok),
    # mahal pada arsip besar dan dijalankan tiap siklus.
    sudah = {(p.artikel_id, p.klien_id) for p in s.query(ArtikelKlien).all()}
    for a in s.query(Artikel).all():
        teks = norm(f"{a.judul or ''} {a.ringkas or ''}")
        for kid, daftar in kk.items():
            hit = next((k for k in daftar if cocok_kata_kunci(teks, k)), None)
            if hit is None or (a.id, kid) in sudah:
                continue
            s.add(ArtikelKlien(artikel_id=a.id, klien_id=kid, kata_kunci=hit))
            sudah.add((a.id, kid))
            n += 1
    s.commit()
    return n


def kategori_untuk_klasifikasi(s: OrmSession) -> list[dict]:
    from app.models import Kategori

    return [
        {"id": r.id, "pola": r.pola, "topik": r.topik, "opd": r.opd, "sla_jam": r.sla_jam}
        for r in s.query(Kategori).filter(Kategori.aktif.is_(True)).order_by(Kategori.urutan, Kategori.id).all()
    ]


def hash_item(judul: str, ringkas: str | None) -> str:
    return hash_teks(judul, ringkas)
