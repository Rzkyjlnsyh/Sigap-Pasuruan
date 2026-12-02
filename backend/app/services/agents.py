"""Agen SIGAP — aturan terjadwal yang menghasilkan PERINGATAN lalu mengirimkannya.

Agen (port dari repo lama, semantik identik):
  krisis     per klien: lonjakan berita negatif 24 jam (>= alert_negatif_min DAN >= alert_kali_rata ×
             rata-rata 7 hari), atau satu berita urgensi tinggi / berpotensi krisis.
  sosmed     per klien: lonjakan percakapan negatif sosmed + posting negatif viral.
  kesehatan  pipeline gagal, sumber tidak tersinkron > 2× interval, lembar pengumpul macet.
  kepatuhan  per klien sekali sepekan: akun OPD tidak posting >= N hari.
  pagi       per klien sekali sehari: ringkasan 24 jam.

Setiap peringatan punya kunci unik sehingga tidak berulang. Tanpa kanal kirim,
peringatan tetap tampil di dasbor (tidak ada yang hilang).
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from app.config import get_settings
from app.db import iso_wib, now_utc, wib
from app.models import (
    Artikel,
    IsuTindak,
    Klien,
    KomentarSosmed,
    KontenSosmed,
    Mention,
    Peringatan,
    Sumber,
    SyncRun,
)
from app.services import notifier
from app.services.settings import ambang

log = logging.getLogger("sigap.agents")


def buat_peringatan(s: OrmSession, klien_id: int | None, jenis: str, tingkat: str, judul: str, isi: str,
                    tautan: str = "", kunci: str | None = None) -> int:
    """Buat peringatan; kunci unik mencegah duplikat (padanan INSERT OR IGNORE repo lama)."""
    from app.core.security import url_aman as _url_aman

    kunci_final = kunci or f"{jenis}:{judul[:80]}"
    ada = s.query(Peringatan).filter(Peringatan.kunci_unik == kunci_final).first()
    if ada:
        return 0
    s.add(
        Peringatan(
            klien_id=klien_id, jenis=jenis, tingkat=tingkat,
            judul=judul[:200], isi=isi[:4000],
            tautan=tautan if _url_aman(tautan) else "",
            kunci_unik=kunci_final,
        )
    )
    s.commit()
    log.info("peringatan baru: %s %s · %s", jenis, tingkat, judul[:80])
    return 1


def _koreksi_klien(s: OrmSession, kid: int) -> dict[int, dict[str, str]]:
    from app.models import Koreksi

    out: dict[int, dict[str, str]] = {}
    for r in s.query(Koreksi).filter(Koreksi.klien_id == kid).all():
        out.setdefault(r.artikel_id, {})[r.medan] = r.nilai_baru
    return out


def _item_klien_query(s: OrmSession, kid: int, sejak: str):
    from app.models import ArtikelKlien

    return s.execute(
        select(Artikel.id, Artikel.judul, Artikel.tautan, Artikel.media, Artikel.tanggal,
               Artikel.pertama_dilihat, Mention.topik, Mention.opd, Mention.sentimen,
               Mention.urgensi, Mention.potensi_krisis, Mention.lokasi, Mention.ringkas_ai)
        .join(Mention, Mention.artikel_id == Artikel.id)
        .join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id)
        .where(ArtikelKlien.klien_id == kid, Artikel.tanggal >= sejak)
    ).all()


def agen_krisis(s: OrmSession, klien: Klien, amb: dict, kini) -> int:
    kid = klien.id
    hari = kini.date()
    items = [dict(r._mapping) for r in _item_klien_query(s, kid, (hari - timedelta(days=8)).isoformat())]
    kor = _koreksi_klien(s, kid)
    for it in items:
        for medan, nilai in kor.get(it["id"], {}).items():
            it[medan] = nilai
    batas24 = iso_wib(kini - timedelta(hours=24))
    baru = [
        i for i in items
        if (iso_wib(i["pertama_dilihat"]) or "") >= batas24
        and (i["tanggal"] or "") >= (hari - timedelta(days=2)).isoformat()
    ]
    lama = [i for i in items if (i["tanggal"] or "") < (hari - timedelta(days=1)).isoformat()]
    neg24 = Counter(i["topik"] for i in baru if i["sentimen"] == "negatif")
    neg7 = Counter(i["topik"] for i in lama if i["sentimen"] == "negatif")
    n = 0
    for topik, jml in neg24.items():
        rata = neg7.get(topik, 0) / 7.0
        if jml >= int(amb.get("alert_negatif_min", 3)) and jml >= float(amb.get("alert_kali_rata", 3)) * rata:
            contoh = [i for i in baru if i["topik"] == topik and i["sentimen"] == "negatif"][:5]
            isi = (
                f'{jml} berita negatif tentang "{topik}" dalam 24 jam (rata-rata 7 hari sebelumnya {rata:.1f}/hari).\n'
                f'OPD: {contoh[0]["opd"] or "-"}\n\n'
                + "\n".join(
                    f'• {c["judul"][:140]} — {c["media"] or "-"}'
                    + (f' · {c["lokasi"]}' if c["lokasi"] else "")
                    for c in contoh
                )
            )
            n += buat_peringatan(
                s, kid, "krisis", "kritis", f"Lonjakan isu negatif: {topik}", isi,
                contoh[0]["tautan"] or "", f"krisis:{kid}:{topik}:{hari.isoformat()}",
            )
    for i in baru:
        if i["sentimen"] == "negatif" and ((i["urgensi"] or 0) >= int(amb.get("alert_urgensi_min", 4)) or i["potensi_krisis"]):
            isi = (
                f'{i["judul"]}\n{i["media"] or "-"} · {i["topik"]} · urgensi {i["urgensi"] or "-"}'
                + (" · berpotensi krisis" if i["potensi_krisis"] else "")
                + f'\n{i["ringkas_ai"] or ""}'
            )
            n += buat_peringatan(
                s, kid, "krisis", "tinggi", f'Berita mendesak: {i["judul"][:120]}', isi,
                i["tautan"] or "", f"urgensi:{kid}:{i['id']}",
            )
    return n


def _sosmed_24jam(s: OrmSession, kid: int, kini):
    b24 = wib(kini - timedelta(hours=24)).isoformat(timespec="minutes")
    b48 = wib(kini - timedelta(hours=48)).isoformat(timespec="minutes")
    posting = [
        dict(r._mapping)
        for r in s.query(KontenSosmed)
        .filter(
            KontenSosmed.klien_id == kid,
            KontenSosmed.jenis_akun.notin_(["resmi_opd", "pemkab"]),
            KontenSosmed.waktu >= kini - timedelta(days=8),
        )
        .all()
    ]
    komentar = [
        dict(r._mapping)
        for r in s.query(KomentarSosmed).filter(KomentarSosmed.klien_id == kid, KomentarSosmed.waktu >= kini - timedelta(days=8)).all()
    ]
    def baru_p(p):
        w = iso_wib(p["waktu"]) or ""
        pd = iso_wib(p["pertama_dilihat"]) or ""
        return w >= b24 or (pd >= b24 and w >= b48)
    p24 = [p for p in posting if baru_p(p)]
    p_lama = [p for p in posting if not baru_p(p)]
    k24 = [c for c in komentar if (iso_wib(c["waktu"]) or "") >= b24]
    k_lama = [c for c in komentar if (iso_wib(c["waktu"]) or "") < b24]
    return p24, p_lama, k24, k_lama


def agen_sosmed(s: OrmSession, klien: Klien, amb: dict, kini) -> int:
    kid = klien.id
    hari = kini.date().isoformat()
    p24, p_lama, k24, _ = _sosmed_24jam(s, kid, kini)
    neg24 = Counter(p["topik"] for p in p24 if p["sentimen"] == "negatif")
    neg24.update(c["topik"] for c in k24 if c["sentimen"] == "negatif" and c["topik"])
    neg7 = Counter(p["topik"] for p in p_lama if p["sentimen"] == "negatif")
    neg7.update(c["topik"] for c in _sosmed_24jam(s, kid, kini)[3] if c["sentimen"] == "negatif" and c["topik"])
    n = 0
    for topik, jml in neg24.items():
        if not topik or topik.startswith("Lain"):
            continue
        rata = neg7.get(topik, 0) / 7.0
        if jml >= int(amb.get("alert_negatif_min", 3)) and jml >= float(amb.get("alert_kali_rata", 3)) * rata:
            contoh = sorted(
                [p for p in p24 if p["topik"] == topik and p["sentimen"] == "negatif"],
                key=lambda p: -((p["suka"] or 0) + (p["komentar"] or 0) + (p["bagikan"] or 0)),
            )[:4]
            isi = (
                f'{jml} posting/komentar negatif di media sosial tentang "{topik}" dalam 24 jam '
                f"(rata-rata 7 hari sebelumnya {rata:.1f}/hari).\n\n"
                + "\n".join(
                    f"• {p['platform']} {p['akun']}: {(p['teks'] or '').replace(chr(10), ' ')[:140]}"
                    for p in contoh
                )
            )
            n += buat_peringatan(
                s, kid, "krisis", "kritis", f"Lonjakan percakapan negatif di sosmed: {topik}", isi,
                contoh[0]["url"] or "", f"sosmed-krisis:{kid}:{topik}:{hari}",
            )
    ai = int(amb.get("sosmed_viral_interaksi", 500))
    at = int(amb.get("sosmed_viral_tayang", 10000))
    for p in p24:
        interaksi = (p["suka"] or 0) + (p["komentar"] or 0) + (p["bagikan"] or 0)
        if p["sentimen"] == "negatif" and (interaksi >= ai or (p["tayang"] or 0) >= at):
            isi = (
                f"{p['platform']} · {p['akun']} · {interaksi} interaksi"
                + (f" · {p['tayang']} tayangan" if p["tayang"] else "")
                + f"\nTopik: {p['topik'] or '-'}\n\n{(p['teks'] or '')[:500]}"
            )
            n += buat_peringatan(
                s, kid, "krisis", "tinggi", f"Posting negatif ramai di {p['platform']}", isi,
                p["url"] or "", f"sosmed-viral:{kid}:{p['url'] or (p['teks'] or '')[:60]}",
            )
    return n


def agen_kesehatan(s: OrmSession, amb: dict, kini) -> int:
    n = 0
    hari = kini.date().isoformat()
    run = s.query(SyncRun).order_by(SyncRun.id.desc()).first()
    if run and run.status == "gagal":
        n += buat_peringatan(s, None, "kesehatan", "kritis", "Pipeline berita GAGAL", run.pesan or "-",
                             "", f"pipa-gagal:{run.id}")
    macet = []
    for sumber in s.query(Sumber).filter(Sumber.aktif.is_(True)).all():
        batas = kini - timedelta(hours=2 * float(sumber.interval_jam or 6) + 12)
        # kolom DB disimpan naive-UTC → wajib dinormalkan ke WIB sebelum dibandingkan dgn `kini` (aware)
        if sumber.terakhir_sync is None or wib(sumber.terakhir_sync) < batas:
            macet.append(
                f"• {sumber.nama} — terakhir {iso_wib(sumber.terakhir_sync) or 'belum pernah'} "
                f"(interval {sumber.interval_jam} jam)"
            )
    for k in s.query(Klien).filter(Klien.aktif.is_(True), Klien.lembar_sosmed != "").all():
        if k.lembar_terakhir is None or wib(k.lembar_terakhir) < kini - timedelta(hours=18):
            macet.append(
                f"• Lembar sosmed {k.kode} (pengumpul) — data terbaru "
                f"{iso_wib(k.lembar_terakhir) or 'belum pernah'}; pengumpul mungkin berhenti"
            )
    if macet:
        n += buat_peringatan(
            s, None, "kesehatan", "perhatian", f"{len(macet)} sumber berita tidak tersinkron",
            "Periksa di Pengaturan → Sumber (tombol Uji):\n" + "\n".join(macet), "", f"sumber:{hari}",
        )
    return n


def agen_kepatuhan(s: OrmSession, klien: Klien, amb: dict, kini) -> int:
    from app.services.social_monitor import rating_opd

    tahun, minggu, _ = kini.isocalendar()
    kunci = f"kepatuhan:{klien.id}:{tahun}-W{minggu:02d}"
    if s.query(Peringatan).filter(Peringatan.kunci_unik == kunci).first():
        return 0
    batas = int(amb.get("alert_kepatuhan_hari", 7))
    r = rating_opd(s, klien.id)
    sepi = []
    for o in r["opd"]:
        for a in o["akun"]:
            if a["posting_terakhir"]:
                from app.db import parse_iso

                pt = parse_iso(a["posting_terakhir"])
                hari = (kini - wib(pt)).days if pt else 0
                if hari >= batas:
                    sepi.append((hari, o["nama"], a["platform"], a["username"]))
    if not sepi:
        return 0
    sepi.sort(reverse=True)
    isi = (
        f"{len(sepi)} akun resmi OPD tidak memposting >= {batas} hari (hanya akun yang datanya terbaca):\n"
        + "\n".join(f"• {o} — {p} {u} ({h} hari)" for h, o, p, u in sepi[:20])
    )
    return buat_peringatan(s, klien.id, "kepatuhan", "perhatian",
                           f"Akun OPD tidak aktif ({len(sepi)} akun)", isi, "", kunci)


def agen_pagi(s: OrmSession, klien: Klien, amb: dict, kini) -> int:
    if kini.hour >= int(amb.get("ringkas_pagi_jam", 6)) + 3:
        return 0
    kid = klien.id
    kunci = f"pagi:{kid}:{kini.date().isoformat()}"
    from datetime import UTC

    batas24_utc = (kini - timedelta(hours=24)).astimezone(UTC).replace(tzinfo=None)
    items = [
        dict(r._mapping)
        for r in _item_klien_query(s, kid, (kini.date() - timedelta(days=3)).isoformat())
        if r.pertama_dilihat and r.pertama_dilihat >= batas24_utc
    ]
    kor = _koreksi_klien(s, kid)
    for it in items:
        for medan, nilai in kor.get(it["id"], {}).items():
            it[medan] = nilai
    neg = [i for i in items if i["sentimen"] == "negatif"]
    topik = Counter(i["topik"] for i in neg).most_common(3)
    terbuka = (
        s.query(IsuTindak)
        .filter(IsuTindak.klien_id == kid, IsuTindak.status.notin_(["selesai", "diabaikan"]))
        .count()
    )
    try:
        p24, _, k24, _ = _sosmed_24jam(s, kid, kini)
        baris_sosmed = (
            f"\n• Sosmed: {len(p24)} posting publik ({sum(1 for p in p24 if p['sentimen'] == 'negatif')} negatif), "
            f"{len(k24)} komentar warga ({sum(1 for c in k24 if c['sentimen'] == 'negatif')} negatif)"
        )
    except Exception:
        baris_sosmed = ""
    isi = (
        f"Ringkasan 24 jam — {klien.nama}\n"
        f"• {len(items)} berita baru, {len(neg)} negatif, {sum(1 for i in items if i['sentimen'] == 'positif')} positif\n"
        f"• Isu negatif teratas: {', '.join(f'{t} ({j})' for t, j in topik) or 'tidak ada'}\n"
        f"• Isu dalam tindak lanjut: {terbuka}{baris_sosmed}\n\nTeratas:\n"
        + ("\n".join(f"• {i['judul'][:130]} — {i['media'] or '-'}" for i in (neg or items)[:5]) or "-")
    )
    return buat_peringatan(s, kid, "pagi", "info", f"Ringkasan pagi {kini.strftime('%d/%m/%Y')}", isi,
                           str(amb.get("dasbor_url") or ""), kunci)


def _kanal(s: OrmSession, klien_id: int | None) -> tuple[list[str], list[str], list[str]]:
    st = get_settings()
    if klien_id is None:
        return (
            notifier._daftar(st.owner_email),
            notifier._daftar(st.owner_telegram),
            notifier._daftar(st.owner_wa),
        )
    k = s.get(Klien, klien_id)
    if not k:
        return [], [], []
    return notifier._daftar(k.notif_email), notifier._daftar(k.notif_telegram), notifier._daftar(k.notif_wa)


def kirim_tertunda(s: OrmSession) -> int:
    """Kirim peringatan < 24 jam yang belum terkirim; perbarui status kirim."""
    terkirim = 0
    batas = now_utc() - timedelta(hours=24)
    for p in (
        s.query(Peringatan)
        .filter(Peringatan.terkirim.is_(None), Peringatan.dibuat >= batas)
        .order_by(Peringatan.id)
        .all()
    ):
        hasil, galat = notifier.kirim_satu(_kanal(s, p.klien_id), p.judul, p.isi, p.tautan)
        if galat:
            p.status_kirim = ("gagal (diulang): " + "; ".join(galat))[:300]
        else:
            p.terkirim = now_utc()
            p.status_kirim = ", ".join(hasil) if hasil else "hanya dasbor (kanal belum diatur)"
            terkirim += 1
        s.commit()
    return terkirim


def jalankan(s: OrmSession | None = None) -> int:
    from app.db import session

    milik_sendiri = s is None
    s = s or session()
    try:
        amb = ambang(s)
        kini = wib(now_utc())
        n = agen_kesehatan(s, amb, kini)
        for klien in s.query(Klien).filter(Klien.aktif.is_(True)).all():
            for fn in (agen_krisis, agen_sosmed, agen_kepatuhan, agen_pagi):
                try:
                    n += fn(s, klien, amb, kini)
                except Exception as e:
                    log.warning("agen %s gagal untuk %s: %s", fn.__name__, klien.kode, e)
        kirim_tertunda(s)
        return n
    finally:
        if milik_sendiri:
            s.close()
