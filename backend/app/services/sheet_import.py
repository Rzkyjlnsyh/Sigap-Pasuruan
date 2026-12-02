"""Impor lembar sosmed dari Google Sheet pengumpul eksternal (kontrak lembar pengumpul).

Pengumpul membuka Meta & TikTok lalu MENAMBAHKAN baris ke spreadsheet berformat baku.
SIGAP membaca XLSX itu (openpyxl — menggantikan parser XLSX stdlib repo lama),
memperbaiki format, menyamarkan akun warga, memberi label, lalu menggabung tanpa duplikat.
"""
from __future__ import annotations

import hashlib
import io
import logging
import re
from collections import Counter
from datetime import datetime, timedelta

import httpx
from openpyxl import load_workbook

from app.core.security import url_aman
from app.db import WIB, now_utc, parse_iso
from app.models import AkunSosmed, Klien, KomentarSosmed, KontenSosmed, Opd, SosmedPosting, SosmedSnapshot, SyncRun
from app.services.classifier import klasifikasi_leksikon, muat_gazetteer
from app.services.pipeline.cleaner import kategori_untuk_klasifikasi
from app.services.settings import ambang

log = logging.getLogger("sigap.lembar")

PLATFORM_LEMBAR = ("instagram", "facebook", "tiktok", "threads")

KOLOM = {
    "daftar_akun": ["platform", "akun", "url", "opd", "jenis_akun", "aktif", "catatan"],
    "posting": ["diambil_pada", "platform", "akun", "id_posting", "url_posting", "waktu_posting", "jenis_konten",
                "teks", "tagar", "suka", "komentar", "bagikan", "simpan", "tayang", "url_gambar", "lokasi", "sumber"],
    "profil": ["diambil_pada", "platform", "akun", "nama_tampil", "pengikut", "mengikuti", "jumlah_posting",
               "terverifikasi", "status", "catatan"],
    "komentar": ["diambil_pada", "platform", "id_posting", "id_komentar", "waktu_komentar", "teks", "suka", "dibalas_akun"],
}

ALIAS_PLATFORM = {"ig": "instagram", "insta": "instagram", "fb": "facebook", "tt": "tiktok", "tik tok": "tiktok",
                  "threads.net": "threads"}
USERNAME_RE = re.compile(r"^@?[A-Za-z0-9_.]{2,40}$")
LEMBAGA = re.compile(r"\b(kabupaten|kab\b|kab\.|pemkab|pemkot|pemprov|pemerintah|dinas|dukcapil|disdukcapil|dispendukcapil|"
                     r"kecamatan|kelurahan|desa|polres|polsek|polda|bidhumas|humas|kodim|koramil|pendim|bpbd|rsud|puskesmas|"
                     r"satpol|dprd|dpr|bmkg|kementerian|badan|bupati|gubernur|setda|sekretariat|uptd)\b", re.I)
LEMBAGA_USER = re.compile(r"(kabpas|kab[._]?pasuruan|pemkab|pemkot|pemprov|dinas|dinkes|dispend|dukcapil|disperindag|indag|"
                          r"diskominfo|kominfo|satpol|polpp|polres|polsek|polda|humas|kodim|koramil|bpbd|rsud|puskesmas|"
                          r"kecamatan|kelurahan|dprd|kemen|bmkg|bkpsdm|bappeda|setwan|inspektorat)", re.I)
KAB_PASURUAN = re.compile(r"(kabpas|kab[._ ]?pasuruan|kabupaten pasuruan|pemkab[._ ]?pasuruan)", re.I)
KOMUNITAS_USER = re.compile(r"(pasuruan|prigen|pandaan|sukorejo|bangil|gempol|tosari|purwosari|beji|grati|tutur|nongkojajar|"
                            r"jatim|siaga|hits|kekinian|hariini|galeri|spill|leaks|apik|pesona|tugu|update|info|berita|news|"
                            r"warta|media|official|channel|tv)", re.I)
MEDIA = re.compile(r"(\.com|\.id\b|\bnews\b|berita|warta|radar|media|\btv\b|\binfo|update|terkini|jpnn|kompas|detik|"
                   r"tribun|times|suara|portal|kabar|seputar|inside|lensa|official)", re.I)


def samarkan(platform: str, username: str) -> str:
    return "warga-" + hashlib.sha256(f"{platform}:{username or ''}".encode()).hexdigest()[:6]


def samarkan_sebutan(teks: str) -> str:
    return re.sub(r"@[A-Za-z0-9_.]{2,40}", "@…", teks or "")


def baku_platform(v: str) -> str:
    return ALIAS_PLATFORM.get((v or "").strip().lower(), (v or "").strip().lower())


def baku_waktu(v) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", s):  # nomor seri tanggal Excel
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(s))).replace(tzinfo=WIB).isoformat(timespec="minutes")
        except (ValueError, OverflowError):
            return None
    if isinstance(v, datetime):
        return v.replace(tzinfo=WIB).isoformat(timespec="minutes")
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})(?::\d{2})?", s)
    if not m:
        return None
    try:
        return datetime.fromisoformat(f"{m.group(1)} {int(m.group(2)):02d}:{m.group(3)}").replace(tzinfo=WIB).isoformat(timespec="minutes")
    except ValueError:
        return None


def baku_angka(v) -> int | None:
    """'1200' · '1,2 rb' · '1.2K' · '1.200' → int; kosong/tak terbaca → None."""
    s = str(v if v is not None else "").strip().lower().replace(" ", "")
    if not s:
        return None
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)(rb|ribu|k|jt|juta|m)?", s)
    if not m:
        return None
    angka, satuan = m.group(1), m.group(2)
    if satuan:
        return int(round(float(angka.replace(",", ".")) * (1000 if satuan in ("rb", "ribu", "k") else 1_000_000)))
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", angka):
        return int(re.sub(r"[.,]", "", angka))
    try:
        return int(float(angka.replace(",", ".")))
    except ValueError:
        return None


def username_dari_url(platform: str, url: str) -> str | None:
    pola = {
        "tiktok": r"tiktok\.com/@([A-Za-z0-9_.]+)",
        "threads": r"threads\.(?:net|com)/@([A-Za-z0-9_.]+)",
        "instagram": r"instagram\.com/(?!p/|reel/|reels/|tv/|stories/)([A-Za-z0-9_.]+)/(?:p|reel)/",
        "facebook": r"facebook\.com/(?!permalink|story|photo|watch|share|groups|profile\.php)([A-Za-z0-9_.-]{3,})/(?:posts|videos|photos)/",
    }
    m = re.search(pola.get(platform, r"$^"), url or "")
    return m.group(1).lower() if m else None


def baca_xlsx(data: bytes) -> dict[str, list[dict]]:
    """{nama_tab: [ {judul_kolom: nilai} ]} — baris pertama = judul kolom."""
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out: dict[str, list[dict]] = {}
    for ws in wb.worksheets:
        baris_semua = list(ws.iter_rows(values_only=True))
        if not baris_semua:
            out[ws.title] = []
            continue
        judul = [str(j or "").strip().lower() for j in baris_semua[0]]
        daftar = []
        for b in baris_semua[1:]:
            d = {judul[i]: ("" if i >= len(b) or b[i] is None else str(b[i]).strip()) for i in range(len(judul))}
            if any(d.values()):
                daftar.append(d)
        out[ws.title] = daftar
    wb.close()
    return out


def unduh_lembar(url: str) -> bytes:
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})", url or "")
    if not m:
        raise ValueError("bukan alamat Google Sheet")
    ekspor = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=xlsx"
    with httpx.Client(timeout=90.0, follow_redirects=True) as klien:
        r = klien.get(ekspor, headers={"User-Agent": "SIGAP-Lembar/2.0"})
    if not r.content.startswith(b"PK"):
        raise RuntimeError('sheet tidak bisa diunduh — bagikan sebagai "siapa saja yang memiliki link: pelihat"')
    return r.content[:25_000_000]


def impor(s, klien: Klien, data: bytes) -> dict:
    """Impor satu lembar → ringkasan {posting: Counter, profil, komentar, perbaikan, alasan}."""
    lembar = baca_xlsx(data)
    kategori = kategori_untuk_klasifikasi(s)
    amb = ambang(s)
    _wilayah, _kec, _desa = muat_gazetteer()
    now = now_utc()
    resmi: dict[tuple[str, str], dict] = {}
    for r in s.query(AkunSosmed).filter(AkunSosmed.klien_id == klien.id, AkunSosmed.aktif.is_(True)).all():
        resmi[(r.platform, r.username.lower())] = {"id": r.id, "opd_id": r.opd_id, "jenis": _jenis_opd(s, r)}
        if r.platform == "instagram":
            resmi.setdefault(("threads", r.username.lower()), resmi[(r.platform, r.username.lower())])
    nama_ke_user: dict[tuple[str, str], str] = {}
    for p in lembar.get("profil", []):
        u, nt = (p.get("akun") or "").lstrip("@"), (p.get("nama_tampil") or "").strip().lower()
        if USERNAME_RE.match(u or "") and nt:
            nama_ke_user[(baku_platform(p.get("platform")), nt)] = u.lower()

    hasil = {"posting": Counter(), "profil": Counter(), "komentar": Counter()}
    perbaikan: Counter = Counter()
    alasan: Counter = Counter()
    calon_resmi: Counter = Counter()
    tanggal_terbaru = ""

    def akun_baku(platform: str, akun: str, url: str) -> str | None:
        mentah = (akun or "").strip()
        if USERNAME_RE.match(mentah):
            return mentah.lstrip("@").lower()
        u = username_dari_url(platform, url) or nama_ke_user.get((platform, mentah.lower()))
        if u:
            perbaikan["akun: nama tampilan → username"] += 1
            return u
        return None

    def jenis_akun(platform: str, username: str | None, tampil: str) -> tuple[str, dict | None]:
        r = resmi.get((platform, username or ""))
        if r:
            return ("pemkab" if r["jenis"] == "Pemkab" else "resmi_opd"), r
        teks = f"{username or ''} {tampil or ''}"
        if LEMBAGA.search(teks) or LEMBAGA_USER.search(username or ""):
            if KAB_PASURUAN.search(teks):
                calon_resmi[(platform, username or tampil)] += 1
            return "lembaga", None
        if MEDIA.search(teks) or KOMUNITAS_USER.search(username or ""):
            return "media", None
        return "warga", None

    for b in lembar.get("posting", []):
        pf = baku_platform(b.get("platform"))
        eid = (b.get("id_posting") or "").strip()
        url = (b.get("url_posting") or "").strip()
        waktu_s = baku_waktu(b.get("waktu_posting"))
        if pf not in PLATFORM_LEMBAR:
            alasan[f"posting: platform tidak dikenal ({b.get('platform') or 'kosong'})"] += 1
            hasil["posting"]["dilewati"] += 1
            continue
        if not eid or not waktu_s:
            alasan["posting: id/waktu kosong atau tak terbaca"] += 1
            hasil["posting"]["dilewati"] += 1
            continue
        if url and not url_aman(url):
            alasan["posting: url_posting bukan http(s)"] += 1
            hasil["posting"]["dilewati"] += 1
            continue
        user, tampil = akun_baku(pf, b.get("akun"), url), (b.get("akun") or "").strip()
        jenis, r = jenis_akun(pf, user, tampil)
        teks = b.get("teks") or ""
        if jenis == "warga":
            akun_simpan, tampil_simpan, teks = samarkan(pf, user or tampil), None, samarkan_sebutan(teks)
        else:
            akun_simpan = user or tampil
            tampil_simpan = tampil if tampil and tampil.lower() != (user or "") else None
        lab = klasifikasi_leksikon(teks, "", "", kategori, amb)
        w = parse_iso(waktu_s)
        angka = {x: baku_angka(b.get(x)) for x in ("suka", "komentar", "bagikan", "simpan", "tayang")}
        url_gambar = b.get("url_gambar") if url_aman(b.get("url_gambar") or "") else None
        ada = s.query(KontenSosmed).filter_by(klien_id=klien.id, platform=pf, external_id=eid).first()
        nilai = dict(
            url=url or None, akun=akun_simpan, nama_tampil=tampil_simpan, jenis_akun=jenis,
            akun_id=(r["id"] if r else None), opd_id=(r["opd_id"] if r else None),
            waktu=w, tanggal=(w.date().isoformat() if w else None),
            jenis_konten=(b.get("jenis_konten") or "").strip().lower() or None,
            teks=teks, tagar=(b.get("tagar") or "").strip() or None,
            suka=angka["suka"], komentar=angka["komentar"], bagikan=angka["bagikan"],
            simpan=angka["simpan"], tayang=angka["tayang"],
            url_gambar=url_gambar, lokasi_tag=(b.get("lokasi") or "").strip() or None,
            sumber=(b.get("sumber") or "").strip() or None,
            diambil_pada=parse_iso(baku_waktu(b.get("diambil_pada")) or ""),
            diperbarui=now, sentimen=lab["sentimen"], skor=lab["skor_leksikon"],
            topik=lab["topik"], opd_label=lab["opd"], lokasi=lab["lokasi"] or None, presisi=lab["presisi"],
        )
        if ada:
            for k_, v_ in nilai.items():
                setattr(ada, k_, v_)
            hasil["posting"]["diperbarui"] += 1
        else:
            s.add(KontenSosmed(klien_id=klien.id, platform=pf, external_id=eid, pertama_dilihat=now, **nilai))
            hasil["posting"]["baru"] += 1
        if r:
            row = s.query(SosmedPosting).get((r["id"], eid))
            if row is None:
                s.add(SosmedPosting(akun_id=r["id"], external_id=eid, waktu=w or now,
                                    judul=(teks or "")[:300], tautan=url, suka=angka["suka"],
                                    komentar=angka["komentar"], ditonton=angka["tayang"], dilihat_pertama=now))
            else:
                row.suka = angka["suka"] if angka["suka"] is not None else row.suka
                row.komentar = angka["komentar"] if angka["komentar"] is not None else row.komentar
            hasil["posting"]["akun resmi"] += 1
        hasil["posting"]["warga (disamarkan)" if jenis == "warga" else f"jenis {jenis}"] += 1
        t = baku_waktu(b.get("diambil_pada")) or ""
        tanggal_terbaru = max(tanggal_terbaru, t)

    for p in lembar.get("profil", []):
        pf = baku_platform(p.get("platform"))
        user = akun_baku(pf, p.get("akun"), "")
        r = resmi.get((pf, user or ""))
        if not r:
            hasil["profil"]["bukan akun resmi (dilewati)"] += 1
            continue
        status = (p.get("status") or "ok").strip().lower()
        s.add(SosmedSnapshot(akun_id=r["id"], waktu=parse_iso(baku_waktu(p.get("diambil_pada")) or "") or now,
                             status="ok" if status == "ok" else status,
                             pengikut=baku_angka(p.get("pengikut")),
                             jumlah_posting=baku_angka(p.get("jumlah_posting")),
                             pesan="lembar pengumpul"))
        akun = s.get(AkunSosmed, r["id"])
        akun.status_terakhir = "ok" if status == "ok" else status
        akun.pesan_terakhir = "dibaca dari lembar pengumpul"
        akun.terakhir_sync = now
        hasil["profil"]["akun resmi diperbarui"] += 1

    for c in lembar.get("komentar", []):
        pf = baku_platform(c.get("platform"))
        eid = (c.get("id_komentar") or "").strip()
        if pf not in PLATFORM_LEMBAR or not eid:
            alasan["komentar: platform/id_komentar tak sah"] += 1
            hasil["komentar"]["dilewati"] += 1
            continue
        teks = samarkan_sebutan(c.get("teks") or "")
        lab = klasifikasi_leksikon(teks, "", "", kategori, amb)
        dibalas = (c.get("dibalas_akun") or "").strip().lower()
        s.add(KomentarSosmed(
            klien_id=klien.id, platform=pf, external_id=eid,
            id_posting=(c.get("id_posting") or "").strip(),
            waktu=parse_iso(baku_waktu(c.get("waktu_komentar")) or ""),
            teks=teks, suka=baku_angka(c.get("suka")),
            dibalas_akun=True if dibalas == "ya" else False if dibalas == "tidak" else None,
            diambil_pada=parse_iso(baku_waktu(c.get("diambil_pada")) or ""),
            sentimen=lab["sentimen"], skor=lab["skor_leksikon"], topik=lab["topik"],
        ))
        hasil["komentar"]["diimpor"] += 1

    hasil["akun_baru_diusulkan"] = sum(1 for d in lembar.get("daftar_akun", []) if "temuan" in (d.get("catatan") or "").lower())
    hasil["calon_resmi"] = dict(calon_resmi)
    if calon_resmi:
        from app.services.agents import buat_peringatan

        try:
            buat_peringatan(
                s, klien.id, "kepatuhan", "info", f"{len(calon_resmi)} akun lembaga Kab. Pasuruan belum terdaftar",
                "Ditemukan pengumpul sosmed dan tampaknya akun resmi. Tinjau lalu tambahkan di menu Kata Kunci & Akun bila benar:\n"
                + "\n".join(f"• {p} · {u}" for p, u in sorted(calon_resmi)),
                "", f"calon-resmi:{klien.id}:{','.join(sorted(f'{p}:{u}' for p, u in calon_resmi))[:180]}",
            )
        except Exception:  # pragma: no cover
            pass
    if tanggal_terbaru:
        k = s.get(Klien, klien.id)
        k.lembar_terakhir = parse_iso(tanggal_terbaru)
    s.commit()
    hasil["perbaikan"], hasil["alasan"] = dict(perbaikan), dict(alasan)
    return hasil


def _jenis_opd(s, akun: AkunSosmed) -> str:
    if akun.opd_id:
        o = s.get(Opd, akun.opd_id)
        if o:
            return o.jenis
    return "Lainnya"


def jalankan_impor(s, kode: str | None = None, berkas: str | None = None) -> None:
    q = s.query(Klien).filter(Klien.aktif.is_(True))
    if kode:
        q = q.filter(Klien.kode == kode)
    else:
        q = q.filter(Klien.lembar_sosmed.isnot(None), Klien.lembar_sosmed != "")
    for k in q.all():
        mulai = now_utc()
        try:
            data = open(berkas, "rb").read() if berkas else unduh_lembar(k.lembar_sosmed)
            h = impor(s, k, data)
        except Exception as e:
            s.add(SyncRun(mulai=mulai, selesai=now_utc(), sumber=f"lembar:{k.kode}", status="gagal", pesan=str(e)[:300]))
            s.commit()
            log.error("%s GAGAL: %s", k.kode, e)
            continue
        ringkas = "; ".join(f"{t} {dict(h[t])}" for t in ("posting", "profil", "komentar"))
        s.add(SyncRun(mulai=mulai, selesai=now_utc(), sumber=f"lembar:{k.kode}",
                      jumlah_masuk=sum(h["posting"][x] for x in ("baru", "diperbarui", "dilewati")),
                      jumlah_diterima=h["posting"]["baru"] + h["posting"]["diperbarui"],
                      jumlah_gagal=h["posting"]["dilewati"] + h["komentar"]["dilewati"],
                      status="sukses", pesan=ringkas[:1500]))
        from app.core.audit import catat_audit

        catat_audit(s, "jadwal", "impor_lembar", k.kode, None, ringkas[:300])
        s.commit()
        log.info("%s · %s", k.kode, ringkas)
    try:
        from app.services.agents import jalankan as jalankan_agen

        jalankan_agen(s)
    except Exception as e:  # pragma: no cover
        log.warning("agen gagal: %s", str(e)[:200])
