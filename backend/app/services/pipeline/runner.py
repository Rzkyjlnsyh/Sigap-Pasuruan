"""Orkestrator pipeline: panen → bersihkan → simpan → petakan klien → LLM → agen.

Padanan `sigap_pipa.py::jalankan` + `perkaya_llm` + `klasifikasi_ulang` repo lama.
"""
from __future__ import annotations

import logging
import threading
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.db import now_utc
from app.models import Artikel, Kategori, Mention, Sumber, SyncRun
from app.services.classifier import klasifikasi_leksikon, muat_gazetteer
from app.services.llm import (
    biaya_hari_ini,
    hash_teks,
    muat_cache,
    panggil_llm,
    simpan_cache,
    validasi_hasil,
)
from app.services.pipeline import cleaner, crawler
from app.services.settings import ambang

log = logging.getLogger("sigap.pipeline")

# Kunci siklus: jadwal APScheduler + tombol "jalankan job" + CLI bisa bertabrakan;
# tanpa kunci, dua siklus merangas artikel yang sama (duplikat / boros kuota LLM).
# ponytail: hanya menutup satu proses. Bila kelak dijalankan multi-worker, ganti ke
# kunci DB (SELECT ... FOR UPDATE pada tabel pengaturan) atau penguncian berkas.
_KUNCI_SIKLUS = threading.Lock()


def jalankan(s: OrmSession, **kwargs: Any) -> dict[str, Any]:
    """Jalankan satu siklus; bila siklus lain sedang jalan, lewati dengan catatan."""
    if not _KUNCI_SIKLUS.acquire(blocking=False):
        log.warning("pipeline dilewati: siklus lain masih berjalan")
        return {
            "panen": 0, "diterima": 0, "baru": 0, "llm": 0, "dilewati": True,
            "catatan": ["siklus pipeline lain masih berjalan — permintaan ini dilewati"],
        }
    try:
        return _siklus(s, **kwargs)
    finally:
        _KUNCI_SIKLUS.release()



def panen(s: OrmSession, semua_sumber: bool = False, amb: dict | None = None) -> tuple[list[crawler.ItemMentah], list[str]]:
    """Tarik semua sumber aktif yang jatuh tempo. Kembalikan (item mentah, catatan per sumber)."""
    amb = amb or ambang(s)
    toleransi = int(amb.get("panen_toleransi_menit", 90))
    jeda = min(1.0, float(amb.get("sosmed_jeda_detik", 4)) * 0.25)
    semua: list[crawler.ItemMentah] = []
    catatan: list[str] = []
    for sumber in (
        s.query(Sumber)
        .filter(Sumber.aktif.is_(True), Sumber.dikecualikan.is_(False))
        .order_by(Sumber.jenis.desc(), Sumber.nama)
        .all()
    ):
        if not semua_sumber and not crawler.jatuh_tempo(sumber.terakhir_sync, sumber.interval_jam, toleransi):
            catatan.append(f"{sumber.nama}: dilewati (interval {sumber.interval_jam} jam)")
            continue
        h = crawler.tarik_sumber(sumber, jeda_detik=jeda)
        sumber.terakhir_sync = now_utc()
        if h.galat or not h.kode.startswith("2"):
            sumber.jumlah_terakhir = 0
            catatan.append(f"{sumber.nama}: HTTP {h.kode} ({h.galat or 'gagal'})")
            log.warning("%-36s gagal: %s %s", sumber.nama, h.kode, h.galat or "")
            continue
        sumber.jumlah_terakhir = len(h.items)
        semua.extend(h.items)
        catatan.append(f"{sumber.nama}: {len(h.items)} item")
        log.info("%-36s HTTP %s → %d item", sumber.nama, h.kode, len(h.items))
    # Website resmi OPD: status situs + terbitan (early warning dari kanal sendiri)
    try:
        from app.services import situs_opd

        item_situs, ringkas_situs = situs_opd.panen(s, paksa=semua_sumber, amb=amb)
        semua.extend(item_situs)
        catatan.append(ringkas_situs)
    except Exception as e:  # kegagalan situs OPD tidak boleh menjatuhkan panen RSS
        catatan.append(f"Website OPD: gagal ({str(e)[:90]})")
        log.warning("website OPD gagal: %s", str(e)[:200])
    s.commit()
    return semua, catatan


def perkaya_llm(s: OrmSession, amb: dict[str, Any], batas_item: int | None = None, aktor: str = "pipeline") -> tuple[int, str]:
    """Kirim berita tanpa label AI ke LLM, batch demi batch, dengan cache & batas biaya."""
    if not amb.get("llm_aktif"):
        return 0, "LLM dimatikan di pengaturan"
    from app.services import ai_provider

    if not ai_provider.konfigurasi(s).siap:
        return 0, "penyedia AI belum dikonfigurasi (isi kunci di Pengaturan)"
    from app.services.llm import model_aktif

    model = model_aktif(amb)
    versi = str(amb.get("prompt_versi", "v1"))
    ub = max(1, int(amb.get("llm_batch", 20)))
    maks = int(batas_item or amb.get("llm_batas_item_per_run", 400))
    batas_biaya = float(amb.get("llm_batas_biaya_harian", 50000))
    if biaya_hari_ini(s) >= batas_biaya:
        return 0, f"batas biaya AI harian tercapai (Rp {biaya_hari_ini(s):.0f})"

    kategori = [
        {"id": r.id, "topik": r.topik, "opd": r.opd}
        for r in s.query(Kategori).filter(Kategori.aktif.is_(True)).order_by(Kategori.urutan).all()
    ]
    _, kec, _ = muat_gazetteer()
    kec_nama = list(kec.values())
    from app.models import ArtikelKlien, Klien
    from app.services.konfig_klien import baca_konfig_crawler

    baris = s.execute(
        select(Mention.id, ArtikelKlien.klien_id, Mention.artikel_id, Artikel.judul, Artikel.ringkas, Artikel.media)
        .join(Artikel, Artikel.id == Mention.artikel_id)
        .join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id)
        .where(Mention.model.is_(None))
        .order_by(ArtikelKlien.klien_id.asc(), Artikel.tanggal.desc(), Artikel.id.desc())
        .limit(maks)
    ).all()
    if not baris:
        return 0, "semua item sudah berlabel AI"

    peta_klien = {k.id: k for k in s.query(Klien).all()}
    per_klien: dict[int, list] = {}
    for b in baris:
        per_klien.setdefault(int(b.klien_id), []).append(b)

    amb_kirim = dict(amb)
    amb_kirim["_kategori_aktif"] = kategori
    diperbarui = panggilan = gagal = 0
    for kid, grup in per_klien.items():
        k_obj = peta_klien.get(kid)
        cfg_k = baca_konfig_crawler(k_obj, amb)
        if not cfg_k.get("ai_aktif", True):
            continue
        batas_k = float(k_obj.batas_biaya_ai_harian) if k_obj else batas_biaya
        for awal in range(0, len(grup), ub):
            if biaya_hari_ini(s) >= batas_biaya or biaya_hari_ini(s, kid) >= batas_k:
                log.warning("batas biaya AI harian tercapai (klien=%s) — sisa batch dilewati", kid)
                break
            batch = grup[awal : awal + ub]
            kunci_cache = [hash_teks(b.judul, b.ringkas) for b in batch]
            hasil_batch: dict[int, dict] = {}
            sisa: list[int] = []
            for n, kc in enumerate(kunci_cache):
                h = muat_cache(s, kc, model, versi)
                if h:
                    hasil_batch[n] = h
                else:
                    sisa.append(n)
            if sisa:
                kirim = [{"judul": batch[n].judul, "ringkas": batch[n].ringkas, "media": batch[n].media} for n in sisa]
                hasil, galat = panggil_llm(s, kirim, amb_kirim, aktor, klien_id=kid)
                panggilan += 1
                if galat:
                    gagal += 1
                    log.warning("batch %d gagal: %s", awal // ub + 1, galat)
                    continue
                for h in hasil:
                    try:
                        n = int(h.get("i")) - 1
                    except (TypeError, ValueError):
                        continue
                    if 0 <= n < len(kirim):
                        simpan_cache(s, kunci_cache[sisa[n]], model, versi, h)
                        s.commit()
                        hasil_batch[sisa[n]] = h
            bersih = validasi_hasil(
                [dict(v, i=n + 1) for n, v in sorted(hasil_batch.items())], batch, kategori, kec_nama
            )
            for n, v in bersih.items():
                m = s.get(Mention, batch[n].id)
                if m is None:
                    continue
                if v["sentimen"]:
                    m.sentimen = v["sentimen"]
                if v["topik"]:
                    m.topik, m.opd, m.kode_kategori = v["topik"], v["opd"] or m.opd, v["kode_kategori"]
                if v["intensitas"]:
                    m.intensitas = v["intensitas"]
                if v["urgensi"]:
                    m.urgensi = v["urgensi"]
                m.potensi_krisis = v["krisis"]
                m.target = v["target"]
                if v["lokasi"]:
                    m.lokasi = v["lokasi"]
                if v["presisi"]:
                    m.presisi = v["presisi"]
                m.lokasi_llm, m.presisi_llm = v["lokasi"], v["presisi"]
                m.topik_llm, m.opd_llm, m.kode_kategori_llm = v["topik"], v["opd"], v["kode_kategori"]
                m.ringkas_ai, m.alasan_ai = v["ringkas"], v["alasan"]
                m.model, m.prompt_versi, m.diubah_oleh, m.diperbarui = model, versi, aktor, now_utc()
                diperbarui += 1
            s.commit()
            log.info("batch %d (klien=%s): %d item | biaya hari ini Rp %.0f", awal // ub + 1, kid, len(bersih), biaya_hari_ini(s))
    return diperbarui, f"ok ({panggilan} panggilan, {gagal} gagal)"


def klasifikasi_ulang(s: OrmSession, aktor: str = "pipeline") -> int:
    """Terapkan taksonomi & ambang TERBARU ke seluruh arsip; label AI diutamakan bila kategorinya masih aktif."""
    kategori = [
        {"id": r.id, "pola": r.pola, "topik": r.topik, "opd": r.opd}
        for r in s.query(Kategori).filter(Kategori.aktif.is_(True)).order_by(Kategori.urutan).all()
    ]
    aktif = {k["topik"]: k for k in kategori}
    amb = ambang(s)
    _wilayah, _kec, _desa = muat_gazetteer()
    n = 0
    for r in s.execute(
        select(Mention.id, Mention.topik_llm, Artikel.judul, Artikel.ringkas, Artikel.kategori_asli)
        .join(Artikel, Artikel.id == Mention.artikel_id)
    ).all():
        k = klasifikasi_leksikon(r.judul, r.ringkas or "", r.kategori_asli or "", kategori, amb)
        if r.topik_llm in aktif:
            ai = aktif[r.topik_llm]
            k.update({"topik": ai["topik"], "opd": ai["opd"], "kode_kategori": ai["id"]})
        m = s.get(Mention, r.id)
        m.topik, m.opd, m.kode_kategori = k["topik"], k["opd"], k["kode_kategori"]
        m.sentimen_leksikon, m.skor_leksikon, m.keyakinan = k["sentimen_leksikon"], k["skor_leksikon"], k["keyakinan"]
        m.lokasi = m.lokasi_llm if m.lokasi_llm else k["lokasi"]
        m.presisi = m.presisi_llm if m.presisi_llm else k["presisi"]
        m.lokasi_bukti, m.wilayah_jenis, m.fokus = k["lokasi_bukti"], k["wilayah_jenis"], k["fokus"]
        m.diperbarui = now_utc()
        n += 1
    for m in s.query(Mention).filter(Mention.model.is_(None)).all():
        m.sentimen = m.sentimen_leksikon
    s.commit()
    return n


def _siklus(
    s: OrmSession,
    panen_baru: bool = True,
    pakai_llm: bool = True,
    klas_ulang: bool = False,
    semua_sumber: bool = False,
    aktor: str = "manual",
    batas_llm: int | None = None,
) -> dict[str, Any]:
    """Satu siklus pipeline penuh. Selalu menulis sync_runs (sukses maupun gagal)."""
    amb = ambang(s)
    run = SyncRun(mulai=now_utc(), sumber="semua", status="jalan")
    s.add(run)
    s.commit()
    rid = run.id
    hasil: dict[str, Any] = {"panen": 0, "diterima": 0, "baru": 0, "llm": 0, "catatan": []}
    try:
        if panen_baru:
            crawler.sinkron_sumber_kata_kunci(s)
            mentah, catatan = panen(s, semua_sumber=semua_sumber, amb=amb)
            hasil["panen"] = len(mentah)
            hasil["catatan"] = catatan
            if mentah:
                bersih = cleaner.bersihkan(mentah, cleaner.kategori_untuk_klasifikasi(s), amb, crawler.kata_kunci_aktif(s))
                hasil["diterima"] = len(bersih)
                hasil["baru"] = cleaner.simpan(s, bersih, aktor)
        hasil["dipetakan_klien"] = cleaner.petakan_klien(s)
        try:
            from app.services import situs_opd

            hasil["dipetakan_situs"] = situs_opd.ikat_klien(s)
        except Exception as e:  # pragma: no cover
            log.warning("ikat klien situs OPD gagal: %s", str(e)[:150])
        if klas_ulang:
            hasil["klasifikasi_ulang"] = klasifikasi_ulang(s, aktor)
        if pakai_llm:
            n, pesan = perkaya_llm(s, amb, batas_item=batas_llm, aktor=aktor)
            hasil["llm"] = n
            hasil["pesan_llm"] = pesan
            if n:
                klasifikasi_ulang(s, aktor)
        run = s.get(SyncRun, rid)
        run.selesai = now_utc()
        run.status = "sukses"
        run.jumlah_masuk = hasil["panen"]
        run.jumlah_diterima = hasil["diterima"]
        run.pesan = " | ".join(hasil["catatan"][:14])[:1800]
        s.commit()
    except Exception as e:
        s.rollback()
        run = s.get(SyncRun, rid)
        if run:
            run.selesai = now_utc()
            run.status = "gagal"
            run.pesan = str(e)[:500]
            s.commit()
        raise

    # agen selalu dijalankan di akhir; kegagalannya tidak menjatuhkan pipeline
    try:
        from app.services.agents import jalankan as jalankan_agen

        hasil["peringatan"] = jalankan_agen(s)
    except Exception as e:  # pragma: no cover
        log.warning("agen gagal: %s", str(e)[:200])
    log.info(
        "selesai | panen %d | diterima %d | baru %d | label AI %d",
        hasil["panen"], hasil["diterima"], hasil["baru"], hasil["llm"],
    )
    return hasil
