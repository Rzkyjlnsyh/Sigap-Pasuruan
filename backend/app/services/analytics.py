"""Agregasi analitik untuk dasbor — menggantikan data-embed.js (dihitung on-demand).

Perbaiki B9 repo lama: dasbor tidak lagi membundel seluruh arsip ke browser;
endpoint API mengembalikan agregat + daftar terpaginasi.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.db import iso_wib, now_utc, wib
from app.models import Artikel, ArtikelKlien, Koreksi, Mention, Sumber, SyncRun
from app.services.classifier import norm
from app.services.settings import ambang


def _baris_artikel(s: OrmSession, klien_id: int | None = None, sejak: str | None = None) -> list[dict]:
    """Gabungan artikel+mention (label final: koreksi > AI > leksikon) milik satu klien."""
    q = (
        select(Artikel, Mention)
        .join(Mention, Mention.artikel_id == Artikel.id)
        .order_by(Artikel.tanggal.desc())
    )
    if klien_id:
        q = q.join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id).where(ArtikelKlien.klien_id == klien_id)
    if sejak:
        q = q.where(Artikel.tanggal >= sejak)
    out: list[dict] = []
    kor: dict[int, dict[str, str]] = {}
    if klien_id:
        for r in s.query(Koreksi).filter(Koreksi.klien_id == klien_id).all():
            kor.setdefault(r.artikel_id, {})[r.medan] = r.nilai_baru
    for a, m in s.execute(q).all():
        d = {
            "id": a.id, "judul": a.judul, "tautan": a.tautan, "terbit": iso_wib(a.terbit),
            "tanggal": a.tanggal or "", "media": a.media, "ringkas": a.ringkas,
            "topik": m.topik, "opd": m.opd, "sentimen": m.sentimen,
            "skor": m.skor_leksikon, "keyakinan": m.keyakinan, "intensitas": m.intensitas,
            "urgensi": m.urgensi, "krisis": m.potensi_krisis, "target": m.target,
            "lokasi": m.lokasi, "presisi": m.presisi, "lokasi_bukti": m.lokasi_bukti,
            "wilayah_jenis": m.wilayah_jenis, "fokus": m.fokus,
            "ringkas_ai": m.ringkas_ai, "alasan_ai": m.alasan_ai,
            "berlabel_ai": bool(m.model), "model": m.model,
            "pertama_dilihat": iso_wib(a.pertama_dilihat),
        }
        k = kor.get(a.id)
        if k:
            d["dikoreksi"] = sorted(k)
            d["sentimen"] = k.get("sentimen", d["sentimen"])
            if "topik" in k:
                d["topik"] = k["topik"]
            if "lokasi" in k:
                d["lokasi"] = k["lokasi"]
                d["presisi"] = "T3" if k["lokasi"] else "T4"
        out.append(d)
    return out


def _hitung(daftar: list[dict], label: str) -> dict:
    c = Counter(b["sentimen"] for b in daftar)
    n = len(daftar)
    return {
        "cakupan": label, "jumlah": n,
        "negatif": c.get("negatif", 0), "netral": c.get("netral", 0), "positif": c.get("positif", 0),
        "persen_negatif": round(100 * c.get("negatif", 0) / max(1, n), 1),
    }


def hitung_isu(items: list[dict], amb: dict, b14: str, b7: str) -> list[dict]:
    """Klaster isu: topik dengan >= isu_min_item berita dalam 14 hari & terbaru >= H-7."""
    min_item = int(amb.get("isu_min_item", 2))
    klaster: dict[str, list[dict]] = defaultdict(list)
    for b in items:
        if (b["tanggal"] or "") >= b14:
            klaster[b["topik"]].append(b)
    isu = []
    for topik, isi in klaster.items():
        if len(isi) < min_item:
            continue
        if max(i["tanggal"] for i in isi) < b7:
            continue
        neg = sum(1 for i in isi if i["sentimen"] == "negatif")
        pos = sum(1 for i in isi if i["sentimen"] == "positif")
        kritis = [i for i in isi if i["sentimen"] == "negatif" and (i["urgensi"] or 0) >= 4]
        if not kritis:
            kritis = [i for i in isi if i["sentimen"] == "negatif" and i["skor"] >= amb.get("isu_kritis_skor", 4)]
        isu.append({
            "topik": topik, "opd": isi[0]["opd"], "jumlah": len(isi),
            "negatif": neg, "positif": pos, "netral": len(isi) - neg - pos, "kritis": len(kritis),
            "kecamatan": Counter(i["lokasi"] for i in isi if i["lokasi"]).most_common(3),
            "contoh": [
                {k: i[k] for k in ("judul", "tautan", "media", "tanggal", "sentimen", "lokasi", "presisi", "urgensi", "ringkas_ai")}
                for i in sorted(isi, key=lambda x: x["tanggal"], reverse=True)[:6]
            ],
            "terbaru": max(i["tanggal"] for i in isi),
        })
    isu.sort(key=lambda x: (-x["kritis"] * 3 - x["negatif"], -x["jumlah"]))
    for i in isu:
        i["tingkat"] = "kritis" if i["kritis"] else ("perhatian" if i["negatif"] >= 2 else "pantau")
    return isu


def ringkasan(s: OrmSession, klien_id: int) -> dict[str, Any]:
    """Muatan Ruang Kendali — pengganti window.SIGAP_DATA (versi ringkas per klien)."""
    amb = ambang(s)
    kini = wib(now_utc())
    hari_ini = kini.date().isoformat()
    b30 = (kini.date() - timedelta(days=30)).isoformat()
    b14 = (kini.date() - timedelta(days=14)).isoformat()
    b7 = (kini.date() - timedelta(days=7)).isoformat()

    items = _baris_artikel(s, klien_id=klien_id)
    kab = [b for b in items if b["wilayah_jenis"] in ("Kabupaten", "Kota & Kabupaten", "Tidak disebut")]
    kota_only = [b for b in items if b["wilayah_jenis"] == "Kota"]
    w30 = [b for b in kab if (b["tanggal"] or "") >= b30]
    w7 = [b for b in kab if (b["tanggal"] or "") >= b7]

    harian_sent = defaultdict(Counter)
    for b in items:
        if b["tanggal"]:
            harian_sent[b["tanggal"]][b["sentimen"]] += 1
    harian = [
        {"tanggal": t, "jumlah": sum(c.values()), **dict(c)}
        for t, c in sorted(harian_sent.items())[-14:]
    ]

    per_media30 = Counter(b["media"] for b in w30).most_common()
    per_topik30 = Counter(b["topik"] for b in w30).most_common()
    per_opd30 = Counter(b["opd"] for b in w30).most_common()
    per_kec30 = Counter(b["lokasi"] for b in w30 if b["lokasi"]).most_common()

    isu = hitung_isu(items, amb, b14, b7)
    run = s.query(SyncRun).order_by(SyncRun.id.desc()).first()
    sumber = [
        {
            "nama": r.nama, "jenis": r.jenis, "aktif": r.aktif,
            "terakhir_sync": iso_wib(r.terakhir_sync), "jumlah_terakhir": r.jumlah_terakhir,
            "interval_jam": r.interval_jam,
        }
        for r in s.query(Sumber).order_by(Sumber.nama).all()
    ]
    return {
        "dibuat": iso_wib(now_utc()),
        "rentang": {
            "awal": min((b["tanggal"] for b in items if b["tanggal"]), default=""),
            "akhir": max((b["tanggal"] for b in items if b["tanggal"]), default=""),
        },
        "jumlah_total": len(items),
        "berlabel_ai": sum(1 for b in items if b["berlabel_ai"]),
        "kabupaten": {
            "semua": _hitung(kab, "semua"),
            "hari_ini": len([b for b in kab if b["tanggal"] == hari_ini]),
            "tujuh_hari": _hitung(w7, "7 hari"),
            "tiga_puluh_hari": _hitung(w30, "30 hari"),
        },
        "kota_only": {"jumlah": len(kota_only), "hari_ini": len([b for b in kota_only if b["tanggal"] == hari_ini])},
        "harian": harian,
        "per_media_30": per_media30,
        "per_topik_30": per_topik30,
        "per_opd_30": per_opd30,
        "per_kecamatan_30": per_kec30,
        "presisi": dict(Counter(b["presisi"] for b in items)),
        "presisi_30": dict(Counter(b["presisi"] for b in w30)),
        "isu": isu,
        "contoh_negatif": sorted(
            (b for b in kab if b["sentimen"] == "negatif"),
            key=lambda x: (-(x["urgensi"] or 0), -x["skor"], x["tanggal"]),
        )[:10],
        "sinkron": {
            "terakhir": iso_wib(run.selesai) if run else None,
            "status": run.status if run else None,
            "masuk": run.jumlah_masuk if run else 0,
            "diterima": run.jumlah_diterima if run else 0,
            "pesan": run.pesan if run else None,
        },
        "sumber": sumber,
        "jadwal": {"pipeline": amb.get("jadwal_pipeline"), "laporan": amb.get("jadwal_laporan")},
    }


def daftar_berita(
    s: OrmSession, klien_id: int, halaman: int = 1, per_halaman: int = 50,
    topik: str | None = None, sentimen: str | None = None, lokasi: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    """Daftar berita terpaginasi + filter (perbaiki B9 — tanpa bundel penuh)."""
    items = _baris_artikel(s, klien_id=klien_id)
    if topik:
        items = [b for b in items if b["topik"] == topik]
    if sentimen:
        items = [b for b in items if b["sentimen"] == sentimen]
    if lokasi:
        items = [b for b in items if b["lokasi"] == lokasi]
    if q:
        qn = norm(q)
        items = [b for b in items if qn in norm(f"{b['judul']} {b['ringkas']} {b['opd']} {b['lokasi']}")]
    total = len(items)
    awal = max(0, (halaman - 1) * per_halaman)
    return {
        "total": total, "halaman": halaman, "per_halaman": per_halaman,
        "items": items[awal : awal + per_halaman],
    }


def detail_berita(s: OrmSession, klien_id: int, artikel_id: int) -> dict | None:
    items = {b["id"]: b for b in _baris_artikel(s, klien_id=klien_id)}
    return items.get(artikel_id)


def akurasi(s: OrmSession, klien_id: int) -> dict:
    """Kesepakatan label mesin vs tinjauan analis (koreksi atau konfirmasi 'benar')."""
    medan_sah = ("sentimen", "topik", "lokasi")
    out: dict[str, Any] = {"target_sampel": 300}
    for medan in medan_sah:
        rows = s.query(Koreksi).filter(Koreksi.klien_id == klien_id, Koreksi.medan == medan).all()
        per: dict[str, dict] = {}
        for sumber in ("ai", "leksikon"):
            sub = [r for r in rows if r.sumber_mesin == sumber]
            if sub:
                benar = sum(1 for r in sub if (r.nilai_mesin or "") == (r.nilai_baru or ""))
                per[sumber] = {
                    "ditinjau": len(sub), "benar": benar,
                    "persen": round(100.0 * benar / len(sub), 1),
                }
        benar = sum(1 for r in rows if (r.nilai_mesin or "") == (r.nilai_baru or ""))
        out[medan] = {
            "ditinjau": len(rows), "benar": benar,
            "persen": round(100.0 * benar / len(rows), 1) if rows else None,
            "per_sumber": per,
        }
    if out["sentimen"]["ditinjau"]:
        neg = [
            r for r in s.query(Koreksi).filter(
                Koreksi.klien_id == klien_id, Koreksi.medan == "sentimen", Koreksi.nilai_baru == "negatif"
            ).all()
        ]
        kena = sum(1 for r in neg if r.nilai_mesin == "negatif")
        out["sentimen"]["recall_negatif"] = round(100.0 * kena / len(neg), 1) if neg else None
    return out


def rekap_opd(s: OrmSession, klien_id: int, hari: int = 30) -> list[dict]:
    """Rekap pemberitaan per OPD (halaman Kinerja OPD)."""
    sejak = (wib(now_utc()).date() - timedelta(days=hari)).isoformat()
    items = _baris_artikel(s, klien_id=klien_id, sejak=sejak)
    per: dict[str, dict] = {}
    for b in items:
        d = per.setdefault(b["opd"] or "Lintas OPD", {"opd": b["opd"] or "Lintas OPD", "n": 0, "neg": 0, "pos": 0, "kritis": 0, "terakhir": ""})
        d["n"] += 1
        if b["sentimen"] == "negatif":
            d["neg"] += 1
            if (b["urgensi"] or 0) >= 4:
                d["kritis"] += 1
        elif b["sentimen"] == "positif":
            d["pos"] += 1
        if b["tanggal"] > d["terakhir"]:
            d["terakhir"] = b["tanggal"]
    for d in per.values():
        d["persen_negatif"] = round(100.0 * d["neg"] / max(1, d["n"]), 1)
    return sorted(per.values(), key=lambda x: (-x["neg"], -x["n"]))


def peta_data(s: OrmSession, klien_id: int, hari: int = 30) -> dict:
    """Data choropleth: jumlah & negatif per kecamatan + daftar berita ber-lokasi & antrean T4."""
    sejak = (wib(now_utc()).date() - timedelta(days=hari)).isoformat()
    items = _baris_artikel(s, klien_id=klien_id, sejak=sejak)
    per_kec: Counter = Counter()
    per_kec_neg: Counter = Counter()
    for b in items:
        if b["lokasi"]:
            per_kec[b["lokasi"]] += 1
            if b["sentimen"] == "negatif":
                per_kec_neg[b["lokasi"]] += 1
    t4 = [b for b in items if b["presisi"] == "T4"][:50]
    berlokasi = [b for b in items if b["lokasi"]][:100]
    return {
        "hari": hari, "sejak": sejak,
        "per_kecamatan": {k: {"jumlah": v, "negatif": per_kec_neg.get(k, 0)} for k, v in per_kec.items()},
        "berlokasi": berlokasi,
        "antrean_t4": t4,
        "presisi": dict(Counter(b["presisi"] for b in items)),
    }
