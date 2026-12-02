"""YouTube Data API v3 — video tentang klien, statistik kanal resmi OPD, komentar warga.

Kuota dijaga (default 8.000 unit/hari dari jatah gratis 10.000); pemakaian tercatat
di ai_usage (tugas 'youtube'). Komentar: nama pengomentar TIDAK disimpan; @sebutan
disamarkan; kanal perorangan disamarkan sebagai warga-xxxxxx.
"""
from __future__ import annotations

import logging
from datetime import timedelta

import httpx

from app.config import get_settings
from app.db import now_utc, parse_iso
from app.models import AiUsage, AkunSosmed, KataKunci, Klien, KomentarSosmed, KontenSosmed, SosmedPosting
from app.services import sheet_import as LB
from app.services.classifier import cocok_kata_kunci, klasifikasi_leksikon, muat_gazetteer, norm
from app.services.pipeline.cleaner import kategori_untuk_klasifikasi
from app.services.settings import ambang

log = logging.getLogger("sigap.youtube")

BIAYA = {"search": 100, "videos": 1, "playlistItems": 1, "commentThreads": 1, "channels": 1}


def _api() -> str:
    return get_settings().youtube_api_key


def unit_hari_ini(s) -> int:
    hari = now_utc().date().isoformat()
    total = sum(
        r.token_masuk
        for r in s.query(AiUsage).filter(AiUsage.tugas == "youtube").all()
        if r.waktu.date().isoformat() == hari
    )
    return int(total)


def panggil(s, sumber: str, param: dict, batas: int) -> dict:
    """GET {API}/{sumber}; catat unit kuota; tolak bila melewati batas harian."""
    biaya = BIAYA[sumber]
    if unit_hari_ini(s) + biaya > batas:
        raise RuntimeError(f"batas kuota harian tercapai ({batas} unit)")
    q = dict(param, key=_api())
    try:
        with httpx.Client(timeout=30.0) as klien:
            r = klien.get(f"https://www.googleapis.com/youtube/v3/{sumber}", params=q,
                          headers={"User-Agent": "SIGAP/2.0"})
        if r.status_code != 200:
            try:
                alasan = r.json()["error"]["errors"][0]["reason"]
            except Exception:
                alasan = f"HTTP {r.status_code}"
            s.add(AiUsage(waktu=now_utc(), tugas="youtube", model="youtube-data-v3", jumlah_item=1,
                          token_masuk=biaya, dipakai_oleh=sumber, status="gagal", pesan=alasan))
            s.commit()
            if alasan in ("commentsDisabled", "videoNotFound", "playlistNotFound"):
                return {"items": []}
            raise RuntimeError(alasan)
        data = r.json()
        s.add(AiUsage(waktu=now_utc(), tugas="youtube", model="youtube-data-v3", jumlah_item=1,
                      token_masuk=biaya, dipakai_oleh=sumber, status="sukses"))
        s.commit()
        return data
    except httpx.HTTPError as e:
        raise RuntimeError(str(e)[:120]) from e


def _jenis_kanal(resmi: dict, channel_id: str, judul: str) -> tuple[str, dict | None]:
    r = resmi.get(channel_id)
    if r:
        return ("pemkab" if r["jenis"] == "Pemkab" else "resmi_opd"), r
    if LB.LEMBAGA.search(judul or "") or LB.LEMBAGA_USER.search(judul or ""):
        return "lembaga", None
    if LB.MEDIA.search(judul or "") or LB.KOMUNITAS_USER.search(judul or ""):
        return "media", None
    return "warga", None


def jalankan(s, kode: str | None = None) -> dict | None:
    if not _api():
        log.info("SIGAP_YOUTUBE_KEY belum diisi — dilewati")
        return None
    amb = ambang(s)
    batas = int(amb.get("youtube_kuota_harian", 8000))
    hari = max(1, min(int(amb.get("youtube_hari", 2)), 30))
    kategori = kategori_untuk_klasifikasi(s)
    _wilayah, _kec, _desa = muat_gazetteer()
    now = now_utc()
    sejak = (now - timedelta(days=hari)).strftime("%Y-%m-%dT%H:%M:%SZ")
    q = s.query(Klien).filter(Klien.aktif.is_(True))
    if kode:
        q = q.filter(Klien.kode == kode)
    ringkas: dict = {}
    for k in q.all():
        hitung = {"video": 0, "baru": 0, "resmi": 0, "komentar": 0, "dibuang_tak_relevan": 0}
        resmi = {
            r.external_id: {"id": r.id, "jenis": _jenis_opd(s, r), "opd_id": r.opd_id}
            for r in s.query(AkunSosmed).filter(
                AkunSosmed.klien_id == k.id, AkunSosmed.platform == "youtube",
                AkunSosmed.aktif.is_(True), AkunSosmed.external_id.like("UC%"),
            ).all()
        }
        kata = [r.kata for r in s.query(KataKunci).filter(
            KataKunci.klien_id == k.id, KataKunci.aktif.is_(True)).all()]
        id_video, asal = [], {}
        galat = None
        try:
            for cid in resmi:
                d = panggil(s, "playlistItems", {"part": "contentDetails", "playlistId": "UU" + cid[2:], "maxResults": 10}, batas)
                for it in d.get("items", []):
                    v = it["contentDetails"]["videoId"]
                    if v not in asal:
                        id_video.append(v)
                        asal[v] = "akun"
            for kk in kata:
                d = panggil(s, "search", {"part": "id", "type": "video", "order": "date",
                                          "publishedAfter": sejak, "regionCode": "ID",
                                          "relevanceLanguage": "id", "maxResults": 25,
                                          "q": (f'"{kk}"' if " " in kk else kk)}, batas)
                for it in d.get("items", []):
                    v = it["id"].get("videoId")
                    if v and v not in asal:
                        id_video.append(v)
                        asal[v] = "kata:" + kk
        except RuntimeError as e:
            galat = str(e)
        video = []
        for i in range(0, len(id_video), 50):
            try:
                d = panggil(s, "videos", {"part": "snippet,statistics", "id": ",".join(id_video[i : i + 50])}, batas)
                video += d.get("items", [])
            except RuntimeError as e:
                galat = galat or str(e)
                break
        for v in video:
            sn, st = v["snippet"], v.get("statistics", {})
            teks = f"{sn.get('title', '')}\n{(sn.get('description') or '')[:1500]}"
            sumber = asal.get(v["id"], "akun")
            jenis, r = _jenis_kanal(resmi, sn.get("channelId"), sn.get("channelTitle"))
            if sumber != "akun" and not r and not any(cocok_kata_kunci(norm(teks), x) for x in kata):
                hitung["dibuang_tak_relevan"] += 1
                continue
            if jenis == "warga":
                akun_simpan, teks = LB.samarkan("youtube", sn.get("channelId", "")), LB.samarkan_sebutan(teks)
            else:
                akun_simpan = sn.get("channelTitle") or ""
            w = parse_iso(sn["publishedAt"].replace("Z", "+00:00"))
            lab = klasifikasi_leksikon(teks, "", "", kategori, amb)
            angka = {x: int(st[y]) if st.get(y) is not None else None
                     for x, y in (("suka", "likeCount"), ("komentar", "commentCount"), ("tayang", "viewCount"))}
            url = f"https://www.youtube.com/watch?v={v['id']}"
            gambar = ((sn.get("thumbnails") or {}).get("high") or {}).get("url")
            ada = (s.query(KontenSosmed).filter_by(klien_id=k.id, platform="youtube", external_id=v["id"]).first())
            nilai = dict(
                url=url, akun=akun_simpan, jenis_akun=jenis,
                akun_id=(r["id"] if r else None), opd_id=(r["opd_id"] if r else None),
                waktu=w, tanggal=(w.date().isoformat() if w else None), jenis_konten="video",
                teks=teks, suka=angka["suka"], komentar=angka["komentar"], tayang=angka["tayang"],
                url_gambar=gambar, sumber=sumber, sentimen=lab["sentimen"], skor=lab["skor_leksikon"],
                topik=lab["topik"], opd_label=lab["opd"], lokasi=lab["lokasi"] or None, presisi=lab["presisi"],
            )
            if ada:
                for kk_, vv in nilai.items():
                    setattr(ada, kk_, vv)
                ada.diperbarui = now_utc()
            else:
                s.add(KontenSosmed(klien_id=k.id, platform="youtube", external_id=v["id"], **nilai))
                hitung["baru"] += 1
            if r:
                row = s.query(SosmedPosting).get((r["id"], v["id"]))
                if row is None:
                    s.add(SosmedPosting(akun_id=r["id"], external_id=v["id"], waktu=w or now,
                                        judul=(sn.get("title") or "")[:300], tautan=url,
                                        suka=angka["suka"], komentar=angka["komentar"],
                                        ditonton=angka["tayang"], dilihat_pertama=now_utc()))
                else:
                    row.suka, row.komentar, row.ditonton = angka["suka"], angka["komentar"], angka["tayang"]
                hitung["resmi"] += 1
            hitung["video"] += 1
        s.commit()

        # komentar video teratas yang hangat & punya komentar
        batas3 = now_utc() - timedelta(days=3)
        teratas = [
            r.external_id for r in s.query(KontenSosmed)
            .filter(KontenSosmed.klien_id == k.id, KontenSosmed.platform == "youtube",
                    KontenSosmed.waktu >= batas3, KontenSosmed.komentar > 0)
            .order_by(KontenSosmed.komentar.desc(), KontenSosmed.tayang.desc())
            .limit(int(amb.get("youtube_komentar_video", 8))).all()
        ]
        for vid in teratas:
            try:
                d = panggil(s, "commentThreads", {"part": "snippet", "videoId": vid, "maxResults": 20,
                                                  "order": "time", "textFormat": "plainText"}, batas)
            except RuntimeError as e:
                galat = galat or str(e)
                break
            for it in d.get("items", []):
                top = it["snippet"]["topLevelComment"]
                sp = top["snippet"]
                teks = LB.samarkan_sebutan(sp.get("textOriginal") or sp.get("textDisplay") or "")
                lab = klasifikasi_leksikon(teks, "", "", kategori, amb)
                w = parse_iso(sp["publishedAt"].replace("Z", "+00:00"))
                row = s.query(KomentarSosmed).filter_by(klien_id=k.id, platform="youtube", external_id=top["id"]).first()
                if row is None:
                    s.add(KomentarSosmed(klien_id=k.id, platform="youtube", external_id=top["id"],
                                         id_posting=vid, waktu=w, teks=teks, suka=sp.get("likeCount"),
                                         dibalas_akun=bool(it["snippet"].get("totalReplyCount")),
                                         diambil_pada=now_utc(), sentimen=lab["sentimen"],
                                         skor=lab["skor_leksikon"], topik=lab["topik"]))
                else:
                    row.suka = sp.get("likeCount")
                hitung["komentar"] += 1
        s.commit()
        from app.models import SyncRun

        s.add(SyncRun(mulai=now, selesai=now_utc(), sumber=f"youtube:{k.kode}",
                      jumlah_masuk=len(id_video), jumlah_diterima=hitung["video"],
                      status="gagal" if galat and not hitung["video"] else "sukses",
                      pesan=f"{hitung} · unit hari ini {unit_hari_ini(s)}/{batas}" + (f" · BERHENTI: {galat}" if galat else "")))
        s.commit()
        log.info("%s · %s", k.kode, hitung)
        ringkas[k.kode] = hitung
    return ringkas


def _jenis_opd(s, akun: AkunSosmed) -> str:
    from app.models import Opd

    if akun.opd_id:
        o = s.get(Opd, akun.opd_id)
        if o:
            return o.jenis
    return "Lainnya"
