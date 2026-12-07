"""Utilitas bersama konektor media sosial: tanggal WIB, sanitasi, & UPSERT anti-duplikat."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session as OrmSession

from app.db import WIB, now_utc, parse_iso
from app.models import KontenSosmed
from app.services.classifier import klasifikasi_leksikon

_RELATIF_RE = re.compile(
    r"(\d+)\s*(detik|menit|jam|hari|minggu|bulan|tahun|second|minute|hour|day|week|month|year)s?",
    re.I,
)
_UNIT_DETIK = {
    "detik": 1, "second": 1,
    "menit": 60, "minute": 60,
    "jam": 3600, "hour": 3600,
    "hari": 86400, "day": 86400,
    "minggu": 7 * 86400, "week": 7 * 86400,
    "bulan": 30 * 86400, "month": 30 * 86400,
    "tahun": 365 * 86400, "year": 365 * 86400,
}
_ANGKA_RE = re.compile(r"([\d.,]+)\s*([kmb]|rb|jt)?", re.I)


@dataclass
class ItemSosmed:
    platform: str
    external_id: str
    url: str
    akun: str
    nama_tampil: str
    jenis_akun: str          # resmi_opd | pemkab | media | lembaga | warga
    jenis_konten: str        # video | short | foto | reel | teks
    teks: str
    tagar: str = ""
    waktu: datetime | None = None
    tanggal: str | None = None
    suka: int | None = None
    komentar: int | None = None
    bagikan: int | None = None
    simpan: int | None = None
    tayang: int | None = None
    url_gambar: str | None = None
    lokasi_tag: str | None = None
    sumber: str = ""
    akun_id: int | None = None
    opd_id: int | None = None


def sanitasi_sel(teks: str | None) -> str:
    """Cegah CSV/Formula injection (sel diawali =, +, -, @) dan bersihkan karakter kontrol."""
    t = (teks or "").replace("\x00", "").strip()
    if t and t[0] in ("=", "+", "\t", "\r"):
        t = "'" + t
    return t


def samarkan_warga(platform: str, username: str) -> str:
    return "warga-" + hashlib.sha256(f"{platform}:{username or ''}".encode()).hexdigest()[:6]


def samarkan_sebutan(teks: str) -> str:
    return re.sub(r"@[A-Za-z0-9_.]{2,40}", "@…", teks or "")


def parse_angka_ringkas(teks: str | None) -> int | None:
    """'1,2 rb x ditonton' / '32.4K views' / '43' → integer."""
    if not teks:
        return None
    m = _ANGKA_RE.search(str(teks))
    if not m:
        return None
    raw, suf = m.group(1), (m.group(2) or "").lower()
    try:
        if suf in ("k", "rb"):
            return int(float(raw.replace(",", ".")) * 1_000)
        if suf in ("m", "jt"):
            return int(float(raw.replace(",", ".")) * 1_000_000)
        if suf == "b":
            return int(float(raw.replace(",", ".")) * 1_000_000_000)
        return int(re.sub(r"[^\d]", "", raw) or 0)
    except ValueError:
        return None


def parse_tanggal_wib(nilai: str | int | float | datetime | None) -> tuple[datetime | None, str | None]:
    """Konversi beragam format tanggal (ISO, YYYY-MM-DD HH:MM, Unix, atau relatif YT) → (naive_utc, 'YYYY-MM-DD' WIB)."""
    if nilai is None:
        return None, None
    if isinstance(nilai, datetime):
        dt = nilai
        if dt.tzinfo is not None:
            dt_wib = dt.astimezone(WIB)
            dt_utc = dt.astimezone(timezone.utc).replace(tzinfo=None)
        else:
            dt_utc = dt
            dt_wib = dt.replace(tzinfo=timezone.utc).astimezone(WIB)
        return dt_utc, dt_wib.date().isoformat()
    if isinstance(nilai, (int, float)) and nilai > 1_000_000_000:
        dt_utc = datetime.fromtimestamp(float(nilai), tz=timezone.utc)
        return dt_utc.replace(tzinfo=None), dt_utc.astimezone(WIB).date().isoformat()

    teks = str(nilai).strip()
    if not teks:
        return None, None

    # 1. Coba format lokal WIB/WITA/WIT lebih dulu agar tidak tergeser +7 jam
    bersih = re.sub(r"\s+(WIB|WITA|WIT)$", "", teks, flags=re.IGNORECASE).strip()
    tz_lokal = WIB
    if re.search(r"\bWITA$", teks, re.IGNORECASE):
        tz_lokal = timezone(timedelta(hours=8))
    elif re.search(r"\bWIT$", teks, re.IGNORECASE):
        tz_lokal = timezone(timedelta(hours=9))
    if "Z" not in bersih and "+" not in bersih[10:] and "T" not in bersih:
        for pola in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
            try:
                lokal = datetime.strptime(bersih, pola).replace(tzinfo=tz_lokal)
                dt_utc = lokal.astimezone(timezone.utc).replace(tzinfo=None)
                return dt_utc, lokal.astimezone(WIB).date().isoformat()
            except ValueError:
                continue

    # 2. Coba format ISO-8601 (dengan T / Z / offset)
    dt = parse_iso(teks)
    if dt is not None:
        wib_dt = dt.replace(tzinfo=timezone.utc).astimezone(WIB)
        return dt, wib_dt.date().isoformat()

    # 2. Coba format relatif YouTube ("2 jam yang lalu", "3 days ago")
    m = _RELATIF_RE.search(teks)
    if m:
        detik = int(m.group(1)) * _UNIT_DETIK[m.group(2).lower()]
        dt_utc = now_utc() - timedelta(seconds=detik)
        wib_dt = dt_utc.replace(tzinfo=timezone.utc).astimezone(WIB)
        return dt_utc, wib_dt.date().isoformat()

    return None, None


def simpan_konten_sosmed(
    s: OrmSession,
    klien_id: int,
    item: ItemSosmed,
    kat: list[dict],
    gaz: dict,
) -> tuple[KontenSosmed, bool]:
    """UPSERT anti-duplikat per (klien_id, platform, external_id). Kembalikan (row, baru)."""
    ext_id = str(item.external_id).strip()[:40]
    plat = item.platform.strip().lower()[:12]
    ada = (
        s.query(KontenSosmed)
        .filter_by(klien_id=klien_id, platform=plat, external_id=ext_id)
        .first()
    )
    now = now_utc()
    if ada:
        for attr in ("suka", "komentar", "bagikan", "simpan", "tayang"):
            v = getattr(item, attr)
            if v is not None:
                setattr(ada, attr, v)
        if item.waktu and not ada.waktu:
            ada.waktu = item.waktu
            ada.tanggal = item.tanggal
        ada.diperbarui = now
        return ada, False

    teks_bersih = samarkan_sebutan(sanitasi_sel(item.teks))[:4000]
    akun_simpan = (
        samarkan_warga(plat, item.akun)
        if item.jenis_akun == "warga" and not item.akun.startswith("warga-")
        else sanitasi_sel(item.akun)[:80]
    )
    from app.services.settings import ambang

    label = klasifikasi_leksikon(teks_bersih, item.tagar or "", item.lokasi_tag or "", kat, ambang(s))
    row = KontenSosmed(
        klien_id=klien_id,
        platform=plat,
        external_id=ext_id,
        url=(item.url or "")[:400] or None,
        akun=akun_simpan[:80] or None,
        nama_tampil=None if item.jenis_akun == "warga" else sanitasi_sel(item.nama_tampil)[:120] or None,
        jenis_akun=(item.jenis_akun or "warga")[:12],
        akun_id=item.akun_id,
        opd_id=item.opd_id,
        waktu=item.waktu,
        tanggal=item.tanggal,
        jenis_konten=(item.jenis_konten or "video")[:12],
        teks=teks_bersih,
        tagar=sanitasi_sel(item.tagar)[:200] or None,
        suka=item.suka,
        komentar=item.komentar,
        bagikan=item.bagikan,
        simpan=item.simpan,
        tayang=item.tayang,
        url_gambar=(item.url_gambar or "")[:400] or None,
        lokasi_tag=sanitasi_sel(item.lokasi_tag)[:80] or None,
        sumber=sanitasi_sel(item.sumber)[:80] or None,
        diambil_pada=now,
        pertama_dilihat=now,
        diperbarui=now,
        sentimen=label["sentimen"],
        skor=label["skor_leksikon"],
        topik=label["topik"],
        opd_label=label["opd"],
        lokasi=label["lokasi"],
        presisi=label["presisi"],
    )
    s.add(row)
    return row, True
