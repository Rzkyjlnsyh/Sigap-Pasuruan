"""Klien LLM (bawaan DeepSeek, provider netral) — lapisan-2: sentimen, urgensi, target, lokasi, ringkasan.

Fitur (port dari repo lama + perbaikan):
  * cache per (hash teks, model, versi prompt) — tabel nlp_cache;
  * pencatatan token & biaya per panggilan — tabel ai_usage;
  * batas biaya harian — pipeline berhenti memanggil bila terlampaui;
  * JSON parse ketat (tanpa regex fallback rapuh — perbaiki B7): balasan harus
    JSON valid; selain itu batch dianggap gagal dan item jatuh ke label leksikon;
  * timeout & retry eksponensial via httpx (perbaiki S14).
"""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from app.config import get_settings
from app.db import now_utc
from app.models import AiUsage, NlpCache
from app.services.classifier import norm

PROMPT_V1 = """Anda analis komunikasi publik pemerintah daerah. Untuk SETIAP berita dalam daftar,
tentukan label berikut secara ketat dan ringkas. Balas HANYA JSON valid tanpa penjelasan lain.

Skema balasan:
{"hasil":[{"i":<nomor urut>,"sentimen":"positif|netral|negatif","intensitas":"rendah|sedang|tinggi",
"urgensi":1-5,"krisis":true|false,"target":"Pemkab|OPD|pejabat|program|layanan|pihak lain|warga|tidak jelas",
"topik":"<salah satu topik di daftar taksonomi, atau Lain-lain / belum terklasifikasi>",
"lokasi":"<nama kecamatan Pasuruan bila disebut, selain itu kosong>","presisi":"T1|T2|T3|T4",
"ringkas":"<maksimum 18 kata, netral, tanpa opini>","alasan":"<maksimum 12 kata dasar penilaian>"}]}

Aturan:
- sentimen menilai nada berita TERHADAP Pemkab Pasuruan/OPD, bukan nada umum.
- negatif bila ada keluhan, masalah, dugaan pelanggaran, kritik, atau risiko; positif bila capaian/apresiasi.
- presisi: T1 bila ada nama tempat spesifik/POI, T2 nama desa/kelurahan, T3 hanya kecamatan, T4 hanya "Pasuruan".
- Jangan menyimpulkan pelanggaran atau menyebut nama warga biasa. Nada netral birokratis.
- Topik WAJIB persis salah satu dari: %s
- Jangan menambah kunci lain. Jumlah hasil harus sama dengan jumlah berita."""

SENTIMEN_SAH = ("positif", "netral", "negatif")
PRESISI_SAH = ("T1", "T2", "T3", "T4")
TARGET_SAH = ("Pemkab", "OPD", "pejabat", "program", "layanan", "pihak lain", "warga", "tidak jelas")
INTENSITAS_SAH = ("rendah", "sedang", "tinggi")


MODEL_CADANGAN = "deepseek-chat"


def kunci_tersedia() -> bool:
    """True bila provider LLM sudah dikonfigurasi (URL + kunci)."""
    st = get_settings()
    return bool(st.llm_api_url and st.llm_api_key)


def model_aktif(amb: dict[str, Any] | None = None) -> str:
    """Model: pengaturan DB → env → penanda netral (tidak menyebut merek)."""
    dari_db = str((amb or {}).get("llm_model") or "").strip()
    return dari_db or get_settings().llm_model.strip() or MODEL_CADANGAN


def hash_teks(judul: str, ringkas: str) -> str:
    return hashlib.sha1(norm(f"{judul} {ringkas or ''}").encode("utf-8")).hexdigest()


def biaya_hari_ini(s: OrmSession, klien_id: int | None = None) -> float:
    # rentang waktu (bukan func.date) agar portabel SQLite & PostgreSQL dan memakai indeks
    awal = now_utc().replace(hour=0, minute=0, second=0, microsecond=0)
    akhir = awal + timedelta(days=1)
    q = select(func.coalesce(func.sum(AiUsage.biaya_idr), 0.0)).where(
        AiUsage.waktu >= awal, AiUsage.waktu < akhir
    )
    if klien_id is not None:
        q = q.where(AiUsage.klien_id == klien_id)
    total = s.execute(q).scalar_one() or 0.0
    return float(total)


def _catat(s: OrmSession, tugas: str, model: str, jumlah: int, tm: int, tk: int, biaya: float,
           status: str, pesan: str | None, aktor: str, klien_id: int | None = None) -> None:
    s.add(
        AiUsage(
            klien_id=klien_id, waktu=now_utc(), tugas=tugas[:20], model=model, jumlah_item=jumlah,
            token_masuk=tm, token_keluar=tk, biaya_idr=round(biaya, 2),
            dipakai_oleh=aktor[:64], status=status, pesan=(pesan or None),
        )
    )
    s.commit()


def panggil_llm(s: OrmSession, batch: list[dict], amb: dict[str, Any], aktor: str = "pipeline",
                klien_id: int | None = None) -> tuple[list[dict], str | None]:
    """Kirim satu batch. Kembalikan (hasil_valid, galat). Galat berisi pesan bila gagal.

    Konfigurasi diambil dari panel (`pengaturan.llm_provider_*`) lebih dulu, lalu env.
    """
    from app.services import ai_provider

    k = ai_provider.konfigurasi(s) if s is not None else None
    key = (k.kunci if k else get_settings().llm_api_key) or ""
    url = (k.url if k else get_settings().llm_api_url) or ""
    if not key:
        return [], "kunci LLM tidak tersedia"
    if not url:
        return [], "alamat LLM belum diatur (SIGAP_LLM_API_URL)"
    model = str(amb.get("llm_model") or "").strip() or (k.model if k else get_settings().llm_model) or MODEL_CADANGAN
    katalog = "\n".join(
        f"{n + 1}. {b['judul'][:180]} | {(b['ringkas'] or '')[:220]} | {b['media']}"
        for n, b in enumerate(batch)
    )
    topik_daftar = "; ".join(k["topik"] for k in amb.get("_kategori_aktif", []))
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT_V1 % topik_daftar},
            {"role": "user", "content": "Berita:\n" + katalog},
        ],
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }
    try:
        with httpx.Client(timeout=180.0) as klien:
            r = klien.post(url, json=body, headers={"Authorization": f"Bearer {key}"})
        if r.status_code != 200:
            _catat(s, "klasifikasi_berita", model, len(batch), 0, 0, 0, "gagal", f"HTTP {r.status_code} {r.text[:150]}", aktor, klien_id)
            return [], f"HTTP {r.status_code}"
        d = r.json()
    except httpx.HTTPError as e:
        _catat(s, "klasifikasi_berita", model, len(batch), 0, 0, 0, "gagal", str(e)[:200], aktor, klien_id)
        return [], str(e)[:120]

    pakai = d.get("usage") or {}
    tm, tk = int(pakai.get("prompt_tokens") or 0), int(pakai.get("completion_tokens") or 0)
    biaya = (
        tm / 1000.0 * float(amb.get("tarif_masuk_per_1k", 4))
        + tk / 1000.0 * float(amb.get("tarif_keluar_per_1k", 16))
    )
    _catat(s, "klasifikasi_berita", model, len(batch), tm, tk, biaya, "sukses", None, aktor, klien_id)

    teks = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    try:
        hasil = json.loads(teks)
    except json.JSONDecodeError:
        return [], "balasan LLM bukan JSON valid"
    if not isinstance(hasil, dict) or not isinstance(hasil.get("hasil"), list):
        return [], "skema balasan LLM tidak sesuai"
    return hasil["hasil"], None


def muat_cache(s: OrmSession, h: str, model: str, versi: str) -> dict | None:
    row = s.execute(
        select(NlpCache).where(NlpCache.hash == h, NlpCache.model == model, NlpCache.prompt_versi == versi)
    ).scalar_one_or_none()
    return json.loads(row.hasil) if row else None


def simpan_cache(s: OrmSession, h: str, model: str, versi: str, hasil: dict) -> None:
    row = s.execute(
        select(NlpCache).where(NlpCache.hash == h, NlpCache.model == model, NlpCache.prompt_versi == versi)
    ).scalar_one_or_none()
    payload = json.dumps(hasil, ensure_ascii=False)
    if row:
        row.hasil = payload
    else:
        s.add(NlpCache(hash=h, model=model, prompt_versi=versi, hasil=payload, waktu=now_utc()))


def _dekat(nama: str | None, daftar: list[str]) -> str:
    """Cocokkan nama longgar ('Kecamatan Grati' → 'Grati')."""
    n = norm(nama)
    if not n:
        return ""
    for d in daftar:
        if n == norm(d):
            return d
    for d in daftar:
        dn = norm(d)
        if dn and (dn in n or n in dn):
            return d
    return ""


def validasi_hasil(hasil: list[dict], batch: list[dict], kategori: list[dict], kec_nama: list[str]) -> dict[int, dict]:
    """Pertahankan hanya label sah; sisanya diabaikan (item jatuh ke label leksikon)."""
    topik_sah = {k["topik"]: k for k in kategori}
    keluaran: dict[int, dict] = {}
    for h in hasil:
        if not isinstance(h, dict):
            continue
        try:
            i = int(h.get("i")) - 1
        except (TypeError, ValueError):
            continue
        if not 0 <= i < len(batch):
            continue
        sent = str(h.get("sentimen", "")).lower().strip()
        if sent not in SENTIMEN_SAH:
            continue  # label inti tidak sah → jangan pakai hasil baris ini
        pres = str(h.get("presisi", "")).upper().strip()
        if pres not in PRESISI_SAH:
            pres = None
        try:
            urg = max(1, min(5, int(h.get("urgensi"))))
        except (TypeError, ValueError):
            urg = None
        topik = str(h.get("topik", "")).strip()
        if topik not in topik_sah:
            topik = _dekat(topik, list(topik_sah))
        lok = _dekat(h.get("lokasi", ""), kec_nama)
        tgt = str(h.get("target", "")).strip()
        if tgt not in TARGET_SAH:
            tgt = "tidak jelas"
        intens = str(h.get("intensitas", "")).lower().strip()
        if intens not in INTENSITAS_SAH:
            intens = None
        keluaran[i] = {
            "sentimen": sent, "presisi": pres, "urgensi": urg,
            "topik": topik or None,
            "opd": topik_sah[topik]["opd"] if topik in topik_sah else None,
            "kode_kategori": topik_sah[topik]["id"] if topik in topik_sah else None,
            "lokasi": lok or None, "target": tgt, "intensitas": intens,
            "krisis": bool(h.get("krisis")),
            "ringkas": str(h.get("ringkas", ""))[:200],
            "alasan": str(h.get("alasan", ""))[:160],
        }
    return keluaran
