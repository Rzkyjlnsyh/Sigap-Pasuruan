"""Pemantau sosmed: scraping publik YouTube/TikTok/Instagram + rating keaktifan OPD.

Kemampuan per platform dinyatakan jujur (port dari sigap_sosmed.py):
  youtube    LENGKAP  — RSS publik kanal (video + statistik + tanggal).
  tiktok     PARSIAL  — statistik profil dari halaman (pengikut & jumlah video).
  instagram  RAWAN    — sering menolak IP server; dicoba, gagal = status 'diblokir'.
  facebook/x TIDAK DIDUKUNG (butuh login).
Tidak ada angka karangan: akun tanpa data TIDAK diberi nilai dan tidak ikut rata-rata.
"""
from __future__ import annotations

import logging
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import timedelta
from typing import Any

import httpx

from app.db import WIB, iso_wib, now_utc, parse_iso, wib
from app.models import AkunSosmed, Opd, SosmedPosting, SosmedSnapshot
from app.services.settings import ambang

log = logging.getLogger("sigap.sosmed")

UA_DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
UA_PONSEL = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"

PLATFORM = ("instagram", "tiktok", "youtube", "facebook", "x")
PLAT_NAMA = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook", "x": "X"}
DIDUKUNG = {"youtube": "lengkap", "tiktok": "parsial", "instagram": "rawan", "facebook": "tidak", "x": "tidak"}

POLA_ALAMAT = [
    ("instagram", re.compile(r"instagram\.com/([A-Za-z0-9_.]{2,30})", re.I)),
    ("tiktok", re.compile(r"tiktok\.com/@([A-Za-z0-9_.]{2,30})", re.I)),
    ("youtube", re.compile(r"youtube\.com/(@[A-Za-z0-9_.-]{2,60}|channel/UC[0-9A-Za-z_-]{22}|c/[A-Za-z0-9_.-]{2,60}|user/[A-Za-z0-9_.-]{2,60})", re.I)),
    ("facebook", re.compile(r"facebook\.com/(?:profile\.php\?id=(\d+)|people/[^/]+/(\d+)|([A-Za-z0-9_.-]{3,80}))", re.I)),
    ("x", re.compile(r"(?:twitter|x)\.com/([A-Za-z0-9_]{2,30})", re.I)),
]
BUKAN_AKUN = {
    "p", "reel", "reels", "explore", "share", "sharer", "sharer.php", "intent", "home", "watch",
    "embed", "tv", "stories", "accounts", "login", "plugins", "dialog", "hashtag", "i", "search",
    "groups", "events", "pages", "tr", "privacy", "invites", "people", "direct", "web",
    "developer", "policies", "about", "help", "legal", "video", "videos", "shorts", "results",
}


def urai_alamat(teks: str) -> tuple[str, str, str] | None:
    """'https://instagram.com/akun' → (platform, username, url) atau None."""
    t = (teks or "").strip()
    for plat, pola in POLA_ALAMAT:
        m = pola.search(t)
        if not m:
            continue
        u = next(g for g in m.groups() if g)
        if u.lower().strip("@") in BUKAN_AKUN:
            return None
        return plat, u.rstrip("/"), normal_url(plat, u)
    return None


def normal_url(plat: str, u: str) -> str:
    u = u.strip().lstrip("@") if plat != "youtube" else u.strip()
    return {
        "instagram": f"https://www.instagram.com/{u}/",
        "tiktok": f"https://www.tiktok.com/@{u}",
        "youtube": f"https://www.youtube.com/{u if '/' in u or u.startswith('@') else '@' + u}",
        "facebook": f"https://www.facebook.com/profile.php?id={u}" if u.isdigit() else f"https://www.facebook.com/{u}",
        "x": f"https://x.com/{u}",
    }[plat]


def normal_username(plat: str, u: str) -> str:
    u = (u or "").strip()
    if plat == "youtube":
        return u if ("/" in u or u.startswith("@")) else "@" + u
    return u.lstrip("@")


# ------------------------------------------------------------------ pengumpul
def _ambil(klien: httpx.Client, url: str, ua: str = UA_DESKTOP, header: dict | None = None) -> httpx.Response:
    h = {"User-Agent": ua, "Accept-Language": "id-ID,id;q=0.9,en;q=0.6"}
    h.update(header or {})
    return klien.get(url, headers=h, follow_redirects=True)


def tarik_youtube(k: httpx.Client, akun: AkunSosmed) -> dict:
    r = _ambil(k, akun.url, header={"Cookie": "CONSENT=YES+1"})
    if r.status_code == 404:
        return {"status": "tidak_ditemukan", "pesan": "kanal tidak ditemukan (alamat/handle berubah?)"}
    if r.status_code != 200:
        return {"status": "gagal", "pesan": f"halaman kanal HTTP {r.status_code}"}
    h = r.text
    m = re.search(r'"externalId":"(UC[0-9A-Za-z_-]{22})"', h) or re.search(r"channel/(UC[0-9A-Za-z_-]{22})", h)
    if not m:
        return {"status": "tidak_ditemukan", "pesan": "ID kanal tidak ditemukan di halaman"}
    sub = re.search(r'"subscriberCountText":\{"accessibility":\{"accessibilityData":\{"label":"([^"]+)"', h)
    time.sleep(1)
    rx = _ambil(k, f"https://www.youtube.com/feeds/videos.xml?channel_id={m.group(1)}")
    if rx.status_code != 200:
        return {"status": "gagal", "pesan": f"umpan RSS HTTP {rx.status_code}"}
    ns = {
        "a": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }
    root = ET.fromstring(rx.text)
    posting = []
    for e in root.findall("a:entry", ns):
        vid = e.findtext("yt:videoId", "", ns)
        stat = e.find("media:group/media:community/media:statistics", ns)
        suka = e.find("media:group/media:community/media:starRating", ns)
        posting.append({
            "id": vid,
            "waktu": e.findtext("a:published", "", ns),
            "judul": e.findtext("a:title", "", ns),
            "tautan": f"https://www.youtube.com/watch?v={vid}",
            "ditonton": int(stat.get("views")) if stat is not None and stat.get("views") else None,
            "suka": int(suka.get("count")) if suka is not None and suka.get("count") else None,
        })
    return {
        "status": "ok", "pengikut": None, "jumlah_posting": None, "posting": posting,
        "external_id": m.group(1),
        "pesan": f"pelanggan: {sub.group(1)}" if sub else "",
    }


def tarik_tiktok(k: httpx.Client, akun: AkunSosmed) -> dict:
    r = _ambil(k, akun.url, ua=UA_PONSEL)
    if r.status_code != 200:
        return {"status": "gagal", "pesan": f"HTTP {r.status_code}"}
    h = r.text
    kode = re.search(r'"statusCode":(\d+)', h)
    if kode and kode.group(1) == "10221":
        return {"status": "tidak_ditemukan", "pesan": "akun tidak ada di TikTok"}
    m = re.search(r'"stats":\{([^}]*)\}', h)
    if not m:
        return {"status": "diblokir", "pesan": "statistik tidak terbaca (tantangan WAF / format berubah)"}
    import json as _json

    st = _json.loads("{" + m.group(1) + "}")
    return {
        "status": "ok", "pengikut": st.get("followerCount"), "jumlah_posting": st.get("videoCount"),
        "posting": [], "pesan": "statistik profil (tanpa daftar video)",
    }


def tarik_instagram(k: httpx.Client, akun: AkunSosmed) -> dict:
    r = _ambil(
        k,
        f"https://i.instagram.com/api/v1/users/web_profile_info/?username={akun.username}",
        header={"x-ig-app-id": "936619743392459"},
    )
    if r.status_code in (401, 403, 429) or "require_login" in r.text:
        return {"status": "diblokir", "pesan": f"Instagram menolak akses publik dari IP ini (HTTP {r.status_code})"}
    if r.status_code == 404:
        return {"status": "tidak_ditemukan", "pesan": "akun tidak ada"}
    if r.status_code != 200:
        return {"status": "gagal", "pesan": f"HTTP {r.status_code}"}
    try:
        u = (r.json().get("data") or {}).get("user") or {}
    except ValueError:
        return {"status": "gagal", "pesan": "balasan bukan JSON"}
    if not u:
        return {"status": "tidak_ditemukan", "pesan": "akun tidak ada / privat"}
    media = u.get("edge_owner_to_timeline_media") or {}
    posting = []
    for e in media.get("edges", []):
        n = e.get("node") or {}
        caption = ((n.get("edge_media_to_caption") or {}).get("edges") or [{}])[0].get("node", {}).get("text", "")
        from datetime import datetime

        posting.append({
            "id": n.get("shortcode") or n.get("id"),
            "waktu": datetime.fromtimestamp(n.get("taken_at_timestamp", 0), WIB).isoformat() if n.get("taken_at_timestamp") else "",
            "judul": (caption or "")[:200],
            "tautan": f"https://www.instagram.com/p/{n.get('shortcode')}/",
            "suka": (n.get("edge_liked_by") or {}).get("count"),
            "komentar": (n.get("edge_media_to_comment") or {}).get("count"),
            "ditonton": n.get("video_view_count"),
        })
    return {
        "status": "ok",
        "pengikut": (u.get("edge_followed_by") or {}).get("count"),
        "jumlah_posting": media.get("count"),
        "posting": posting, "pesan": "",
    }


PENGUMPUL = {"youtube": tarik_youtube, "tiktok": tarik_tiktok, "instagram": tarik_instagram}


def _simpan_hasil(s, akun: AkunSosmed, hasil: dict) -> None:
    from datetime import datetime

    now = now_utc()
    s.add(SosmedSnapshot(akun_id=akun.id, waktu=now, status=hasil["status"],
                         pengikut=hasil.get("pengikut"), jumlah_posting=hasil.get("jumlah_posting"),
                         pesan=(hasil.get("pesan") or "")[:300]))
    for p in hasil.get("posting") or []:
        if not p.get("id") or not p.get("waktu"):
            continue
        try:
            w = datetime.fromisoformat(p["waktu"])
            w = w.astimezone(WIB).replace(tzinfo=None) if w.tzinfo else w
        except ValueError:
            continue
        row = s.query(SosmedPosting).get((akun.id, p["id"]))
        if row is None:
            s.add(SosmedPosting(akun_id=akun.id, external_id=p["id"], waktu=w,
                                judul=(p.get("judul") or "")[:300], tautan=p.get("tautan", ""),
                                suka=p.get("suka"), komentar=p.get("komentar"),
                                ditonton=p.get("ditonton"), dilihat_pertama=now))
        else:
            row.suka, row.komentar, row.ditonton = p.get("suka"), p.get("komentar"), p.get("ditonton")
    akun.status_terakhir = hasil["status"]
    akun.pesan_terakhir = (hasil.get("pesan") or "")[:300]
    akun.terakhir_sync = now
    if hasil.get("external_id"):
        akun.external_id = hasil["external_id"]
    s.commit()


def tarik(s, klien_id: int | None = None, akun_id: int | None = None) -> dict[str, int]:
    """Tarik data semua akun aktif (opsional per klien/akun) — jeda antar permintaan."""
    jeda = float(ambang(s).get("sosmed_jeda_detik", 4))
    q = s.query(AkunSosmed).filter(AkunSosmed.aktif.is_(True))
    if klien_id:
        q = q.filter(AkunSosmed.klien_id == klien_id)
    if akun_id:
        q = q.filter(AkunSosmed.id == akun_id)
    hitung: Counter = Counter()
    with httpx.Client(timeout=30.0) as klien:
        for akun in q.order_by(AkunSosmed.platform, AkunSosmed.id).all():
            fn = PENGUMPUL.get(akun.platform)
            if not fn:
                hasil = {"status": "tidak_didukung",
                         "pesan": f"{akun.platform} butuh login — belum bisa dipantau lewat scraping publik"}
            else:
                try:
                    hasil = fn(klien, akun)
                except Exception as e:
                    hasil = {"status": "gagal", "pesan": str(e)[:200]}
                time.sleep(jeda)
            _simpan_hasil(s, akun, hasil)
            hitung[hasil["status"]] += 1
            log.info("%-9s %-32s %s %s", akun.platform, akun.username[:32], hasil["status"], (hasil.get("pesan") or "")[:60])
    return dict(hitung)


# ------------------------------------------------------------------ penilaian
def skor_akun(s, akun: AkunSosmed, target: float, kini) -> dict[str, Any]:
    """Skor 0-100 dari data nyata; komponen tanpa data tidak dihitung (skor diskalakan)."""
    b30, b7 = kini - timedelta(days=30), kini - timedelta(days=7)
    hasil: dict[str, Any] = {
        "akun_id": akun.id, "platform": akun.platform, "username": akun.username, "url": akun.url,
        "status": akun.status_terakhir or "belum_ditarik", "pesan": akun.pesan_terakhir,
        "terakhir_sync": iso_wib(akun.terakhir_sync), "posting_7h": None, "posting_30h": None,
        "posting_terakhir": None, "pengikut": None, "skor": None, "cakupan": "tanpa data", "asal": akun.asal,
    }
    snap = (
        s.query(SosmedSnapshot)
        .filter(SosmedSnapshot.akun_id == akun.id, SosmedSnapshot.status == "ok")
        .order_by(SosmedSnapshot.waktu)
        .all()
    )
    if snap:
        hasil["pengikut"] = snap[-1].pengikut
    waktu = [w for w in (parse_iso(iso_wib(r.waktu)) for r in s.query(SosmedPosting.waktu).filter(SosmedPosting.akun_id == akun.id).all()) if w]
    komponen: dict[str, tuple[float, float]] = {}
    if waktu:
        p30 = [w for w in waktu if wib(w) >= b30]
        hasil["posting_30h"] = len(p30)
        hasil["posting_7h"] = len([w for w in waktu if wib(w) >= b7])
        akhir = max(waktu)
        hasil["posting_terakhir"] = iso_wib(akhir)
        hari = (kini - wib(akhir)).days
        komponen["frekuensi"] = (min(1.0, len(p30) / max(1, target)) * 50, 50)
        komponen["kebaruan"] = ((30 if hari <= 1 else 24 if hari <= 3 else 15 if hari <= 7 else 6 if hari <= 14 else 0), 30)
        minggu = {min(3, (kini - wib(w)).days // 7) for w in p30 if (kini - wib(w)).days < 28}
        komponen["konsistensi"] = (len(minggu) / 4 * 20, 20)
        hasil["cakupan"] = "lengkap"
    elif len(snap) >= 2 and snap[-1].jumlah_posting is not None:
        akhir = snap[-1]
        awal = next(
            (x for x in snap if x.jumlah_posting is not None and (akhir.waktu - x.waktu).days >= 3), None
        )
        if awal:
            hari = max(1.0, (akhir.waktu - awal.waktu).total_seconds() / 86400)
            laju30 = max(0, akhir.jumlah_posting - awal.jumlah_posting) / hari * 30
            hasil["posting_30h"] = round(laju30, 1)
            komponen["frekuensi"] = (min(1.0, laju30 / max(1, target)) * 50, 50)
            hasil["cakupan"] = "parsial (laju dari jumlah video)"
    if komponen:
        dapat = sum(v for v, _ in komponen.values())
        maks = sum(m for _, m in komponen.values())
        hasil["skor"] = round(dapat / maks * 100, 1)
        hasil["komponen"] = {k: round(v, 1) for k, (v, _) in komponen.items()}
    return hasil


def nilai_huruf(skor: float | None) -> str:
    if skor is None:
        return "—"
    return "A" if skor >= 80 else "B" if skor >= 65 else "C" if skor >= 50 else "D" if skor >= 30 else "E"


def rating_opd(s, klien_id: int) -> dict:
    """Rating keaktifan akun resmi per OPD — tanpa angka karangan."""
    target = float(ambang(s).get("sosmed_target_posting_30h", 12))
    kini = wib(now_utc())
    akun_per_opd: dict[int, list[dict]] = {}
    tanpa_opd: list[dict] = []
    for a in (
        s.query(AkunSosmed)
        .filter(AkunSosmed.klien_id == klien_id, AkunSosmed.aktif.is_(True))
        .order_by(AkunSosmed.platform)
        .all()
    ):
        sk = skor_akun(s, a, target, kini)
        if a.opd_id:
            akun_per_opd.setdefault(a.opd_id, []).append(sk)
        else:
            tanpa_opd.append(sk)
    daftar = []
    for o in s.query(Opd).filter(Opd.klien_id == klien_id, Opd.aktif.is_(True)).order_by(Opd.nama).all():
        akun = akun_per_opd.get(o.id, [])
        bernilai = [a["skor"] for a in akun if a["skor"] is not None]
        skor = round(sum(bernilai) / len(bernilai), 1) if bernilai else None
        keterangan = (
            "belum ada akun terdaftar" if not akun
            else "belum ada data (akun belum bisa ditarik)" if not bernilai
            else (
                f"dinilai dari {len(bernilai)} dari {len(akun)} akun — "
                + ", ".join(sorted({PLAT_NAMA.get(a["platform"], a["platform"]) for a in akun if a["skor"] is None}))
                + " belum terbaca, nilai bisa berubah"
                if len(bernilai) < len(akun)
                else ""
            )
        )
        daftar.append({
            "opd_id": o.id, "nama": o.nama, "jenis": o.jenis, "situs": o.situs,
            "skor": skor, "nilai": nilai_huruf(skor), "jumlah_akun": len(akun),
            "akun_bernilai": len(bernilai),
            "posting_30h": round(sum(a["posting_30h"] or 0 for a in akun), 1) if akun else None,
            "akun": akun, "sebagian": bool(bernilai) and len(bernilai) < len(akun),
            "keterangan": keterangan,
        })
    daftar.sort(key=lambda x: (x["skor"] is None, -(x["skor"] or 0), x["nama"]))
    peringkat = 0
    for d in daftar:
        if d["skor"] is not None:
            peringkat += 1
            d["peringkat"] = peringkat
    return {
        "dibuat": iso_wib(now_utc()), "target_posting_30h": target,
        "metode": (
            "Skor akun = frekuensi (posting 30 hari vs target, bobot 50) + kebaruan posting terakhir (30) "
            "+ konsistensi mingguan 4 pekan (20). Komponen tanpa data tidak dihitung dan skor diskalakan "
            "(ditandai parsial). Skor OPD = rata-rata akun yang punya data. A ≥80, B ≥65, C ≥50, D ≥30, E <30."
        ),
        "kemampuan_platform": DIDUKUNG, "opd": daftar, "akun_tanpa_opd": tanpa_opd,
    }
