"""Layanan Hub Sinkronisasi (berjalan di server pusat / agent.wonten.tech).

Menyediakan ekspor data terisolasi per tenant (`klien_id`) secara inkremental
dan menerima pembaruan daftar pantauan dari server klien tanpa membuka akses ke
kunci AI, token Meta, atau data tenant lain.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session as OrmSession

from app.db import iso_wib, now_utc, parse_iso
from app.models import (
    Artikel,
    ArtikelKlien,
    KataKunci,
    Klien,
    KontenSosmed,
    Mention,
    Opd,
    OpdSitus,
    Peringatan,
    SitusPantau,
    Sumber,
)


def ekspor_inkremental(
    s: OrmSession,
    klien: Klien,
    sejak_iso: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Ekspor artikel, mention, sosmed, isu, peringatan, dan status situs OPD milik `klien`."""
    limit = max(10, min(limit, 500))
    sejak = parse_iso(sejak_iso) if sejak_iso else None
    if sejak is None:
        sejak = now_utc() - timedelta(days=7)

    # 1. Artikel + Mention milik klien sejak cursor
    baris_art = (
        s.query(Artikel, Mention)
        .join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id)
        .outerjoin(Mention, Mention.artikel_id == Artikel.id)
        .filter(
            ArtikelKlien.klien_id == klien.id,
            Artikel.terakhir_dilihat >= sejak,
        )
        .order_by(Artikel.terakhir_dilihat.asc(), Artikel.id.asc())
        .limit(limit)
        .all()
    )
    artikel_out = []
    for art, m in baris_art:
        artikel_out.append({
            "hash_isi": art.hash_isi,
            "tautan": art.tautan,
            "judul": art.judul,
            "ringkas": art.ringkas or "",
            "media": art.media or "",
            "feed": art.feed or "",
            "terbit": art.terbit.isoformat() if art.terbit else None,
            "tanggal": art.tanggal,
            "kategori_asli": art.kategori_asli or "",
            "pertama_dilihat": art.pertama_dilihat.isoformat() if art.pertama_dilihat else None,
            "terakhir_dilihat": art.terakhir_dilihat.isoformat() if art.terakhir_dilihat else None,
            "mention": {
                "topik": m.topik,
                "opd": m.opd,
                "sentimen": m.sentimen,
                "sentimen_leksikon": m.sentimen_leksikon,
                "skor_leksikon": m.skor_leksikon,
                "keyakinan": m.keyakinan,
                "intensitas": m.intensitas,
                "urgensi": m.urgensi,
                "potensi_krisis": bool(m.potensi_krisis),
                "target": m.target,
                "lokasi": m.lokasi or "",
                "presisi": m.presisi or "T4",
                "lokasi_bukti": m.lokasi_bukti or "",
                "wilayah_jenis": m.wilayah_jenis or "Tidak disebut",
                "fokus": m.fokus or "Umum & wilayah",
                "ringkas_ai": m.ringkas_ai,
                "alasan_ai": m.alasan_ai,
                "model": m.model,
                "prompt_versi": m.prompt_versi,
            } if m else None,
        })

    # 2. Konten Sosmed milik klien
    sosmed_rows = (
        s.query(KontenSosmed)
        .filter(KontenSosmed.klien_id == klien.id, KontenSosmed.diperbarui >= sejak)
        .order_by(KontenSosmed.diperbarui.asc(), KontenSosmed.id.asc())
        .limit(limit)
        .all()
    )
    sosmed_out = [
        {
            "platform": r.platform,
            "external_id": r.external_id,
            "url": r.url,
            "akun": r.akun,
            "nama_tampil": r.nama_tampil,
            "jenis_akun": r.jenis_akun,
            "waktu": r.waktu.isoformat() if r.waktu else None,
            "tanggal": r.tanggal,
            "jenis_konten": r.jenis_konten,
            "teks": r.teks,
            "tagar": r.tagar,
            "suka": r.suka,
            "komentar": r.komentar,
            "bagikan": r.bagikan,
            "simpan": r.simpan,
            "tayang": r.tayang,
            "url_gambar": r.url_gambar,
            "lokasi_tag": r.lokasi_tag,
            "sumber": r.sumber,
            "sentimen": r.sentimen,
            "skor": r.skor,
            "topik": r.topik,
            "opd_label": r.opd_label,
            "lokasi": r.lokasi,
            "presisi": r.presisi,
        }
        for r in sosmed_rows
    ]

    # 3. Peringatan
    peringatan_rows = (
        s.query(Peringatan)
        .filter(Peringatan.klien_id == klien.id, Peringatan.dibuat >= sejak)
        .order_by(Peringatan.dibuat.desc())
        .limit(100)
        .all()
    )
    peringatan_out = [
        {
            "jenis": r.jenis,
            "tingkat": r.tingkat,
            "judul": r.judul,
            "isi": r.isi or "",
            "tautan": r.tautan or "",
            "kunci_unik": r.kunci_unik,
            "dibuat": r.dibuat.isoformat() if r.dibuat else None,
        }
        for r in peringatan_rows
    ]

    # 4. Status pantau website OPD
    situs_rows = (
        s.query(OpdSitus, Opd.nama, SitusPantau)
        .join(Opd, Opd.id == OpdSitus.opd_id)
        .outerjoin(SitusPantau, SitusPantau.opd_situs_id == OpdSitus.id)
        .filter(Opd.klien_id == klien.id)
        .all()
    )
    situs_out = [
        {
            "opd_nama": opd_nama,
            "url": st.url,
            "dikecualikan": bool(st.dikecualikan),
            "status": p.status if p else "belum_dicek",
            "http": int(p.http) if p else 0,
            "tls_sah": bool(p.tls_sah) if p else True,
            "terbit_terakhir": p.terbit_terakhir if p else None,
            "jumlah_terbaca": int(p.jumlah_terbaca) if p else 0,
            "pesan": p.pesan if p else "",
            "terakhir_cek": p.terakhir_cek.isoformat() if (p and p.terakhir_cek) else None,
        }
        for st, opd_nama, p in situs_rows
    ]

    server_waktu = now_utc()
    return {
        "klien": {"kode": klien.kode, "nama": klien.nama},
        "sejak_utc": sejak.isoformat(),
        "server_waktu_utc": server_waktu.isoformat(),
        "server_waktu_wib": iso_wib(server_waktu),
        "artikel": artikel_out,
        "sosmed": sosmed_out,
        "peringatan": peringatan_out,
        "situs_pantau": situs_out,
    }


def terima_pantauan_klien(s: OrmSession, klien: Klien, payload: dict[str, Any]) -> dict[str, int]:
    """Sinkronkan kata kunci, OPD, dan situs OPD yang ditambahkan admin dari server klien."""
    from app.core.security import url_aman

    tambah_kata = tambah_opd = tambah_situs = tambah_sumber = 0

    for item in (payload.get("kata_kunci") or [])[:100]:
        kata = str(item.get("kata") or "").strip()[:60]
        if len(kata) < 2:
            continue
        ada = s.query(KataKunci).filter_by(klien_id=klien.id, kata=kata).first()
        if ada:
            ada.aktif = bool(item.get("aktif", True))
        else:
            jml = s.query(KataKunci).filter_by(klien_id=klien.id).count()
            if jml < klien.kuota_kata_kunci:
                s.add(KataKunci(
                    klien_id=klien.id, kata=kata, aktif=bool(item.get("aktif", True)),
                    dibuat_oleh=f"sync:{klien.kode}",
                ))
                tambah_kata += 1

    for item in (payload.get("opd") or [])[:200]:
        nama = str(item.get("nama") or "").strip()[:160]
        if len(nama) < 2:
            continue
        ada = s.query(Opd).filter_by(klien_id=klien.id, nama=nama).first()
        if not ada:
            ada = Opd(
                klien_id=klien.id, nama=nama,
                jenis=str(item.get("jenis") or "Lainnya")[:20],
                situs=str(item.get("situs") or "")[:300],
                aktif=bool(item.get("aktif", True)),
                sumber=f"sync:{klien.kode}",
            )
            s.add(ada)
            s.flush()
            tambah_opd += 1

    for item in (payload.get("situs_opd") or [])[:250]:
        url = str(item.get("url") or "").strip()[:300]
        opd_nama = str(item.get("opd_nama") or "").strip()[:160]
        if not url_aman(url) or not opd_nama:
            continue
        opd = s.query(Opd).filter_by(klien_id=klien.id, nama=opd_nama).first()
        if not opd:
            continue
        ada = s.query(OpdSitus).filter_by(opd_id=opd.id, url=url).first()
        if ada:
            ada.aktif = bool(item.get("aktif", True))
        else:
            jml = s.query(OpdSitus).join(Opd, Opd.id == OpdSitus.opd_id).filter(Opd.klien_id == klien.id).count()
            if jml < klien.kuota_situs_opd:
                st = OpdSitus(
                    opd_id=opd.id, nama=str(item.get("nama") or opd.nama)[:120],
                    url=url, jenis=str(item.get("jenis") or "utama")[:20],
                    aktif=bool(item.get("aktif", True)),
                )
                s.add(st)
                s.flush()
                s.add(SitusPantau(opd_situs_id=st.id, status="belum_dicek"))
                tambah_situs += 1

    for item in (payload.get("sumber") or [])[:100]:
        url = str(item.get("url") or "").strip()[:300]
        nama = str(item.get("nama") or "").strip()[:120]
        if not url_aman(url) or len(nama) < 2:
            continue
        ada = s.query(Sumber).filter_by(url=url).first()
        if not ada:
            jml = s.query(Sumber).filter_by(klien_id=klien.id).count()
            if jml < klien.kuota_sumber:
                s.add(Sumber(
                    klien_id=klien.id, jenis=str(item.get("jenis") or "rss")[:12],
                    nama=nama, url=url, aktif=bool(item.get("aktif", True)),
                    interval_jam=max(1, min(168, int(item.get("interval_jam") or 12))),
                    catatan=f"sync:{klien.kode}",
                ))
                tambah_sumber += 1

    s.commit()
    return {
        "kata_kunci_baru": tambah_kata,
        "opd_baru": tambah_opd,
        "situs_opd_baru": tambah_situs,
        "sumber_baru": tambah_sumber,
    }
