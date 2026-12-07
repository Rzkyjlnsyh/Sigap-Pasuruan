"""Klasifikasi & validasi konten sosmed (TikTok Muse, YouTube, Meta) via DeepSeek AI + NlpCache per tenant."""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session as OrmSession

from app.db import now_utc
from app.models import AiUsage, Klien, KontenSosmed, NlpCache
from app.services import ai_provider
from app.services.konfig_klien import baca_konfig_crawler
from app.services.llm import biaya_hari_ini, hash_teks
from app.services.settings import ambang

log = logging.getLogger("sigap.ai_sosmed")
PROMPT_VERSI = "sos1"


def nilai_konten_sosmed(s: OrmSession, klien_id: int | None = None, maks_item: int | None = None) -> dict[str, Any]:
    """Nilai konten sosmed terbaru memakai DeepSeek AI per tenant (hemat biaya lewat NlpCache & batas harian)."""
    cfg = ai_provider.konfigurasi(s)
    if not cfg.siap:
        return {"status": "dilewati", "pesan": "Penyedia AI belum dikonfigurasi."}

    amb = ambang(s)
    if not amb.get("llm_aktif", True):
        return {"status": "dilewati", "pesan": "LLM dimatikan di pengaturan global."}

    batas_global = float(amb.get("llm_batas_biaya_harian", 50000))
    if biaya_hari_ini(s) >= batas_global:
        return {"status": "batas_biaya", "pesan": "Batas biaya AI harian global tercapai."}

    tarif_in = float(amb.get("tarif_masuk_per_1k", 4)) / 1000.0
    tarif_out = float(amb.get("tarif_keluar_per_1k", 16)) / 1000.0

    qk = s.query(Klien).filter(Klien.aktif.is_(True))
    if klien_id is not None:
        qk = qk.filter(Klien.id == klien_id)
    daftar_klien = qk.order_by(Klien.id).all()

    total_cache = 0
    total_dinilai = 0

    for k in daftar_klien:
        cfg_k = baca_konfig_crawler(k, amb)
        if not cfg_k.get("ai_aktif", True):
            continue
        if biaya_hari_ini(s) >= batas_global or biaya_hari_ini(s, k.id) >= float(k.batas_biaya_ai_harian):
            continue

        batas_k = int(maks_item or cfg_k.get("sosmed_ai_maks_item", 40))
        kandidat = (
            s.query(KontenSosmed)
            .filter(KontenSosmed.klien_id == k.id, KontenSosmed.teks != "")
            .order_by(KontenSosmed.id.desc())
            .limit(batas_k)
            .all()
        )
        perlu: list[tuple[KontenSosmed, str]] = []
        for row in kandidat:
            h = hash_teks(row.teks[:300], row.tagar or "")
            cached = s.get(NlpCache, (h, cfg.model, PROMPT_VERSI))
            if cached:
                try:
                    j = json.loads(cached.hasil)
                    row.sentimen = j.get("sentimen") or row.sentimen
                    row.topik = j.get("topik") or row.topik
                    row.opd_label = j.get("opd") or row.opd_label
                    total_cache += 1
                except Exception:
                    pass
            else:
                perlu.append((row, h))

        if not perlu:
            continue

        batch = perlu[:20]
        daftar = [{"i": idx, "teks": r.teks[:280], "tagar": (r.tagar or "")[:80]} for idx, (r, _) in enumerate(batch)]
        prompt = (
            f"Klasifikasikan setiap postingan media sosial berikut untuk pemantauan isu publik {k.nama}. "
            "Kembalikan JSON array objek {i, sentimen: 'positif'|'netral'|'negatif', topik, opd}. "
            "Hanya JSON valid tanpa teks lain:\n" + json.dumps(daftar, ensure_ascii=False)
        )
        try:
            with httpx.Client(timeout=45.0) as kh:
                resp = kh.post(
                    cfg.url,
                    headers={"Authorization": f"Bearer {cfg.kunci}", "Content-Type": "application/json"},
                    json={
                        "model": cfg.model,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.1,
                    },
                )
            if resp.status_code == 200:
                body = resp.json()
                isi = body["choices"][0]["message"]["content"].strip()
                isi = isi.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
                hasil_ai = json.loads(isi)
                peta = {int(x["i"]): x for x in hasil_ai if isinstance(x, dict) and "i" in x}
                dinilai_k = 0
                for idx, (row, h) in enumerate(batch):
                    j = peta.get(idx)
                    if not j:
                        continue
                    sent = str(j.get("sentimen") or "").lower()
                    if sent in ("positif", "netral", "negatif"):
                        row.sentimen = sent
                    if j.get("topik"):
                        row.topik = str(j["topik"])[:80]
                    if j.get("opd"):
                        row.opd_label = str(j["opd"])[:120]
                    s.merge(
                        NlpCache(
                            hash=h, model=cfg.model, prompt_versi=PROMPT_VERSI,
                            hasil=json.dumps(j, ensure_ascii=False), waktu=now_utc(),
                        )
                    )
                    dinilai_k += 1
                usage = body.get("usage") or {}
                tm, tk = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
                biaya = round(tm * tarif_in + tk * tarif_out, 2)
                s.add(
                    AiUsage(
                        klien_id=k.id, waktu=now_utc(), tugas="klasifikasi_sosmed", model=cfg.model,
                        jumlah_item=dinilai_k, token_masuk=tm, token_keluar=tk, biaya_idr=biaya,
                        dipakai_oleh="ai_sosmed", status="sukses",
                    )
                )
                total_dinilai += dinilai_k
            else:
                s.add(
                    AiUsage(
                        klien_id=k.id, waktu=now_utc(), tugas="klasifikasi_sosmed", model=cfg.model,
                        jumlah_item=len(batch), token_masuk=0, token_keluar=0, biaya_idr=0.0,
                        dipakai_oleh="ai_sosmed", status="gagal", pesan=f"HTTP {resp.status_code}",
                    )
                )
        except Exception as e:
            log.warning("ai_sosmed klien=%s gagal: %s", k.id, e)

    s.commit()
    return {"status": "sukses", "cache": total_cache, "dinilai_ai": total_dinilai}
