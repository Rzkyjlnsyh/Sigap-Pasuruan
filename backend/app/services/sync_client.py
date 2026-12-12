"""Klien Sinkronisasi (berjalan di server klien, mis. 172.26.25.113).

Menarik hasil crawler terklasifikasi dari Hub pusat (`SIGAP_SYNC_HUB_URL`) memakai
Bearer API key per tenant (`SIGAP_SYNC_API_KEY`) dengan UPSERT anti-duplikat, serta
mengirimkan daftar pantauan lokal (kata kunci, OPD, website OPD, sumber) ke Hub.
"""
from __future__ import annotations

import logging
import threading
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy.orm import Session as OrmSession

from app.config import get_settings
from app.db import now_utc, parse_iso
from app.models import (
    Artikel,
    ArtikelKlien,
    KataKunci,
    Klien,
    KontenSosmed,
    Mention,
    Opd,
    OpdSitus,
    Pengaturan,
    Peringatan,
    SitusPantau,
    Sumber,
    SyncRun,
)

log = logging.getLogger("sigap.sync_client")
_KUNCI = threading.Lock()
_CURSOR_KEY = "sync_terakhir_utc"


def _ambil_cursor(s: OrmSession) -> str:
    row = s.get(Pengaturan, _CURSOR_KEY)
    if row and (row.nilai or "").strip():
        return row.nilai.strip()
    return (now_utc() - timedelta(days=7)).isoformat()


def _simpan_cursor(s: OrmSession, iso_val: str) -> None:
    row = s.get(Pengaturan, _CURSOR_KEY)
    if row is None:
        s.add(Pengaturan(
            kunci=_CURSOR_KEY, nilai=iso_val[:120], jenis="teks", kategori="jadwal",
            catatan="Cursor waktu sinkronisasi terakhir dari Hub pusat",
        ))
    else:
        row.nilai = iso_val[:120]
        row.diperbarui = now_utc()


def terapkan_paket_hub(s: OrmSession, klien_id: int, data: dict[str, Any]) -> dict[str, int]:
    """Terapkan payload ekspor Hub ke DB lokal secara idempoten (anti-duplikat)."""
    art_baru = sos_baru = per_baru = 0
    now = now_utc()

    for a in data.get("artikel") or []:
        tautan = str(a.get("tautan") or "").strip()[:700] or None
        hi = str(a.get("hash_isi") or "").strip()[:40]
        if not tautan and not hi:
            continue
        art = s.query(Artikel).filter_by(tautan=tautan).first() if tautan else s.query(Artikel).filter_by(hash_isi=hi).first()
        if art is None:
            art = Artikel(
                tautan=tautan,
                judul=str(a.get("judul") or "")[:400],
                ringkas=a.get("ringkas") or "",
                media=str(a.get("media") or "")[:120],
                feed=str(a.get("feed") or "")[:80],
                terbit=parse_iso(a.get("terbit")),
                tanggal=str(a.get("tanggal") or "")[:10] or None,
                kategori_asli=str(a.get("kategori_asli") or "")[:80],
                hash_isi=hi or "sync",
                pertama_dilihat=parse_iso(a.get("pertama_dilihat")) or now,
                terakhir_dilihat=parse_iso(a.get("terakhir_dilihat")) or now,
            )
            s.add(art)
            s.flush()
            art_baru += 1

        if s.query(ArtikelKlien).filter_by(artikel_id=art.id, klien_id=klien_id).first() is None:
            s.add(ArtikelKlien(artikel_id=art.id, klien_id=klien_id, kata_kunci=str(a.get("kata_kunci") or "")[:60]))

        m_in = a.get("mention")
        if m_in:
            m = s.query(Mention).filter_by(artikel_id=art.id).first()
            if m is None:
                m = Mention(artikel_id=art.id)
                s.add(m)
            for k in (
                "topik", "opd", "sentimen", "sentimen_leksikon",
                "skor_leksikon", "keyakinan", "intensitas", "urgensi", "potensi_krisis",
                "target", "lokasi", "presisi", "lokasi_bukti", "wilayah_jenis", "fokus",
                "ringkas_ai", "alasan_ai", "model", "prompt_versi",
            ):
                if k in m_in:
                    setattr(m, k, m_in[k])
            m.diperbarui = now

    for r in data.get("sosmed") or []:
        plat = str(r.get("platform") or "").strip()[:12]
        ext = str(r.get("external_id") or "").strip()[:40]
        if not plat or not ext:
            continue
        ada = s.query(KontenSosmed).filter_by(klien_id=klien_id, platform=plat, external_id=ext).first()
        if ada is None:
            ada = KontenSosmed(
                klien_id=klien_id, platform=plat, external_id=ext,
                diambil_pada=now, pertama_dilihat=now,
            )
            s.add(ada)
            sos_baru += 1
        for k in (
            "url", "akun", "nama_tampil", "jenis_akun", "tanggal", "jenis_konten",
            "teks", "tagar", "suka", "komentar", "bagikan", "simpan", "tayang",
            "url_gambar", "lokasi_tag", "sumber", "sentimen", "skor", "topik",
            "opd_label", "lokasi", "presisi",
        ):
            if k in r:
                setattr(ada, k, r[k])
        if r.get("waktu"):
            ada.waktu = parse_iso(r["waktu"])
        ada.diperbarui = now

    for r in data.get("peringatan") or []:
        ku = str(r.get("kunci_unik") or "").strip()[:200]
        jdl = str(r.get("judul") or "")[:200]
        if not ku or not jdl:
            continue
        ada = s.query(Peringatan).filter_by(kunci_unik=ku).first()
        if ada is None:
            s.add(Peringatan(
                klien_id=klien_id,
                jenis=str(r.get("jenis") or "krisis")[:12],
                tingkat=str(r.get("tingkat") or "waspada")[:10],
                judul=jdl,
                isi=r.get("isi") or "",
                tautan=str(r.get("tautan") or "")[:500],
                kunci_unik=ku,
                dibuat=parse_iso(r.get("dibuat")) or now,
            ))
            per_baru += 1

    for r in data.get("situs_pantau") or []:
        url = str(r.get("url") or "").strip()
        if not url:
            continue
        st = (
            s.query(OpdSitus)
            .join(Opd, Opd.id == OpdSitus.opd_id)
            .filter(Opd.klien_id == klien_id, OpdSitus.url == url)
            .first()
        )
        if st is None:
            continue
        st.dikecualikan = bool(r.get("dikecualikan", st.dikecualikan))
        p = s.query(SitusPantau).filter_by(opd_situs_id=st.id).first()
        if p is None:
            p = SitusPantau(opd_situs_id=st.id)
            s.add(p)
        p.status = str(r.get("status") or "belum_dicek")[:20]
        p.http = int(r.get("http") or 0)
        p.tls_sah = bool(r.get("tls_sah", True))
        p.terbit_terakhir = str(r.get("terbit_terakhir") or "")[:10] or None
        p.jumlah_terbaca = int(r.get("jumlah_terbaca") or 0)
        p.pesan = str(r.get("pesan") or "")[:300]
        p.terakhir_cek = parse_iso(r.get("terakhir_cek")) or now

    s.commit()
    return {"artikel_baru": art_baru, "sosmed_baru": sos_baru, "peringatan_baru": per_baru}


def kumpul_pantauan_lokal(s: OrmSession, klien_id: int) -> dict[str, Any]:
    kata = [{"kata": r.kata, "aktif": bool(r.aktif)} for r in s.query(KataKunci).filter_by(klien_id=klien_id).all()]
    opd = [{"nama": r.nama, "jenis": r.jenis, "situs": r.situs, "aktif": bool(r.aktif)} for r in s.query(Opd).filter_by(klien_id=klien_id).all()]
    situs = [
        {"opd_nama": opd_nama, "nama": st.nama, "url": st.url, "jenis": st.jenis, "aktif": bool(st.aktif)}
        for st, opd_nama in s.query(OpdSitus, Opd.nama).join(Opd, Opd.id == OpdSitus.opd_id).filter(Opd.klien_id == klien_id).all()
    ]
    sumber = [
        {"jenis": r.jenis, "nama": r.nama, "url": r.url, "aktif": bool(r.aktif), "interval_jam": r.interval_jam}
        for r in s.query(Sumber).filter_by(klien_id=klien_id).all()
    ]
    return {"kata_kunci": kata, "opd": opd, "situs_opd": situs, "sumber": sumber}


def sinkron_dari_hub(s: OrmSession, klien_id: int = 1) -> dict[str, Any]:
    """Tarik data inkremental dari Hub pusat + dorong pembaruan daftar pantauan lokal."""
    st = get_settings()
    hub = st.sync_hub_url.rstrip("/")
    kunci = st.sync_api_key.strip()
    if not hub or not kunci:
        return {"status": "dilewati", "pesan": "SIGAP_SYNC_HUB_URL atau SIGAP_SYNC_API_KEY belum diisi."}
    if not _KUNCI.acquire(blocking=False):
        return {"status": "sibuk", "pesan": "sinkronisasi sedang berjalan"}

    run = SyncRun(mulai=now_utc(), sumber="sync-hub", status="jalan")
    s.add(run)
    s.commit()
    try:
        klien = s.get(Klien, klien_id)
        if klien is None:
            raise RuntimeError("Klien lokal tidak ditemukan.")
        headers = {"Authorization": f"Bearer {kunci}", "Accept": "application/json"}
        sejak = _ambil_cursor(s)
        with httpx.Client(timeout=30.0) as kh:
            # 1. Dorong daftar pantauan lokal ke Hub
            pantauan = kumpul_pantauan_lokal(s, klien_id)
            kh.post(f"{hub}/api/mesin/v1/sync/pantauan", json=pantauan, headers=headers)

            # 2. Tarik hasil crawler inkremental dari Hub
            r = kh.get(
                f"{hub}/api/mesin/v1/sync/tarik",
                params={"sejak": sejak, "limit": st.sync_batch_limit},
                headers=headers,
            )
            if r.status_code != 200:
                raise RuntimeError(f"Hub HTTP {r.status_code}: {r.text[:160]}")
            paket = r.json()

        ringkas = terapkan_paket_hub(s, klien_id, paket)
        if paket.get("server_waktu_utc"):
            _simpan_cursor(s, paket["server_waktu_utc"])

        run.selesai = now_utc()
        run.status = "sukses"
        run.jumlah_masuk = len(paket.get("artikel") or []) + len(paket.get("sosmed") or [])
        run.jumlah_diterima = ringkas["artikel_baru"] + ringkas["sosmed_baru"]
        run.pesan = (
            f"artikel +{ringkas['artikel_baru']}, sosmed +{ringkas['sosmed_baru']}, "
            f"peringatan +{ringkas['peringatan_baru']}"
        )
        s.commit()
        return {"status": "sukses", **ringkas}
    except Exception as e:
        run.selesai = now_utc()
        run.status = "gagal"
        run.pesan = str(e)[:300]
        s.commit()
        log.warning("sinkronisasi Hub gagal: %s", e)
        return {"status": "gagal", "pesan": str(e)[:200]}
    finally:
        _KUNCI.release()
