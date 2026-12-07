"""Klasifikasi & validasi konten sosmed (TikTok Muse, YouTube, Meta) via DeepSeek AI + NlpCache."""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from sqlalchemy.orm import Session as OrmSession

from app.db import now_utc
from app.models import AiUsage, KontenSosmed, NlpCache
from app.services import ai_provider
from app.services.llm import biaya_hari_ini, hash_teks
from app.services.settings import ambang

log = logging.getLogger("sigap.ai_sosmed")
PROMPT_VERSI = "sos1"


def nilai_konten_sosmed(s: OrmSession, klien_id: int | None = None, maks_item: int = 40) -> dict[str, Any]:
    """Nilai konten sosmed terbaru memakai DeepSeek AI (hemat biaya lewat NlpCache & batas harian)."""
    cfg = ai_provider.konfigurasi(s)
    if not cfg.siap:
        return {"status": "dilewati", "pesan": "Penyedia AI belum dikonfigurasi."}

    amb = ambang(s)
    batas_biaya = float(amb.get("llm_batas_biaya_harian", 50000))
    if biaya_hari_ini(s) >= batas_biaya:
        return {"status": "batas_biaya", "pesan": "Batas biaya AI harian tercapai."}

    q = s.query(KontenSosmed).filter(KontenSosmed.teks != "")
    if klien_id:
        q = q.filter(KontenSosmed.klien_id == klien_id)
    kandidat = q.order_by(KontenSosmed.id.desc()).limit(maks_item).all()

    perlu: list[tuple[KontenSosmed, str]] = []
    dari_cache = 0
    for row in kandidat:
        h = hash_teks(row.teks[:300], row.tagar or "")
        cached = s.get(NlpCache, (h, cfg.model, PROMPT_VERSI))
        if cached:
            try:
                j = json.loads(cached.hasil)
                row.sentimen = j.get("sentimen") or row.sentimen
                row.topik = j.get("topik") or row.topik
                row.opd_label = j.get("opd") or row.opd_label
                dari_cache += 1
            except Exception:
                pass
        else:
            perlu.append((row, h))

    dinilai = 0
    if perlu:
        batch = perlu[:20]
        daftar = [{"i": idx, "teks": r.teks[:280], "tagar": (r.tagar or "")[:80]} for idx, (r, _) in enumerate(batch)]
        prompt = (
            "Klasifikasikan setiap postingan media sosial berikut untuk pemantauan isu publik pemda. "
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
                    s.merge(NlpCache(hash=h, model=cfg.model, prompt_versi=PROMPT_VERSI,
                                     hasil=json.dumps(j, ensure_ascii=False), waktu=now_utc()))
                    dinilai += 1
                usage = body.get("usage") or {}
                tm, tk = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
                s.add(AiUsage(
                    waktu=now_utc(), tugas="sosmed", model=cfg.model, jumlah_item=dinilai,
                    token_masuk=tm, token_keluar=tk, biaya_idr=round((tm * 0.004 + tk * 0.012), 2),
                    dipakai_oleh="ai_sosmed", status="sukses",
                ))
        except Exception as e:
            log.warning("ai_sosmed gagal: %s", e)

    s.commit()
    return {"status": "sukses", "cache": dari_cache, "dinilai_ai": dinilai}
