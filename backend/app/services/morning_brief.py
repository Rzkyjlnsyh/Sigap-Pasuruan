"""Kabar Pagi — koran harian PDF gaya klasik untuk pimpinan, dikirim ke Telegram 05.00 WIB.

Port inti sigap_koran.py: rekap berita KEMARIN per klien (label akhir: koreksi > AI > leksikon),
rubrik Berita Utama · Perlu Diwaspadai · Kabar Baik · Kabar Lainnya · Angka Kemarin ·
Dari Media Sosial · Klasemen Sosmed OPD. Akun warga disamarkan; bukan dokumen resmi.
"""
from __future__ import annotations

import html
import logging
import re
from collections import Counter
from datetime import date, timedelta

from app.config import DATA_DIR
from app.db import iso_wib, now_utc, parse_iso, wib
from app.models import Artikel, ArtikelKlien, Klien, Koreksi, Mention
from app.services.classifier import norm, tanpa_html
from app.services.social_monitor import rating_opd

log = logging.getLogger("sigap.koran")

PLAT = {"instagram": "Instagram", "facebook": "Facebook", "tiktok": "TikTok", "threads": "Threads", "youtube": "YouTube"}
HARI_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
         "Agustus", "September", "Oktober", "November", "Desember"]
DIR_KORAN = DATA_DIR / "koran"

_e = html.escape


def _potong(s: str, n: int) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"


def _bersih_judul(j: str) -> str:
    j = (j or "").strip()
    for _ in range(2):
        baru = re.sub(r"\s+[-–|]\s+[^-–|]{2,60}$", "", j)
        if baru == j or len(baru) < 25:
            break
        j = baru
    return j


def _berita_kemarin(s, klien_id: int, tanggal: str) -> list[dict]:
    kor: dict[int, dict[str, str]] = {}
    for r in s.query(Koreksi).filter(Koreksi.klien_id == klien_id).all():
        kor.setdefault(r.artikel_id, {})[r.medan] = r.nilai_baru
    out = []
    for a, m in (
        s.query(Artikel, Mention)
        .join(Mention, Mention.artikel_id == Artikel.id)
        .join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id)
        .filter(ArtikelKlien.klien_id == klien_id, Artikel.tanggal == tanggal)
        .all()
    ):
        if m.wilayah_jenis == "Kota":
            continue
        b = {
            "id": a.id, "judul": a.judul, "ringkas": a.ringkas, "media": a.media, "tautan": a.tautan,
            "topik": m.topik, "opd": m.opd, "sentimen": m.sentimen, "urgensi": m.urgensi,
            "krisis": m.potensi_krisis, "lokasi": m.lokasi, "ringkas_ai": m.ringkas_ai,
        }
        b.update(kor.get(a.id, {}))
        b["judul_bersih"] = _bersih_judul(b["judul"])
        lead = re.sub(r"\s*The post .*$", "", (b["ringkas_ai"] or tanpa_html(b["ringkas"]) or "").strip())
        nl, nj = norm(lead), norm(b["judul_bersih"])
        if nl and (nl in nj or nj.startswith(nl[:40])):
            lead = ""
        b["lead"] = lead
        if (b["topik"] or "").startswith("Lain-lain"):
            b["topik"] = "Umum"
        out.append(b)
    return out


def _pilih_utama(items: list[dict]) -> dict | None:
    neg = [i for i in items if i["sentimen"] == "negatif"]
    if neg:
        ramai = Counter(i["topik"] for i in neg)
        return max(neg, key=lambda i: (ramai[i["topik"]], i.get("urgensi") or 0, int(bool(i.get("krisis"))), len(i["lead"])))
    if not items:
        return None
    ramai = Counter(i["topik"] for i in items).most_common(1)
    kandidat = [i for i in items if ramai and i["topik"] == ramai[0][0]] or items
    return max(kandidat, key=lambda i: len(i["lead"]))


def _sosmed_kemarin(s, klien_id: int, tanggal: str) -> dict | None:
    from app.models import KomentarSosmed, KontenSosmed
    from app.models import Opd as TOpd

    posting = (
        s.query(KontenSosmed).filter(KontenSosmed.klien_id == klien_id, KontenSosmed.tanggal == tanggal).all()
    )
    komentar = (
        s.query(KomentarSosmed)
        .filter(KomentarSosmed.klien_id == klien_id)
        .all()
    )
    komentar = [c for c in komentar if c.waktu and iso_wib(c.waktu)[:10] == tanggal]
    if not posting and not komentar:
        return None
    pub, resmi = [], []
    for p in posting:
        d = {
            "platform": p.platform, "akun": p.akun, "jenis_akun": p.jenis_akun, "teks": p.teks,
            "sentimen": p.sentimen, "topik": p.topik,
            "interaksi": (p.suka or 0) + (p.komentar or 0) + (p.bagikan or 0), "tayang": p.tayang, "opd": None,
        }
        if p.opd_id:
            o = s.get(TOpd, p.opd_id)
            d["opd"] = o.nama if o else None
        (resmi if p.jenis_akun in ("resmi_opd", "pemkab") else pub).append(d)
    return {"publik": pub, "resmi": resmi,
            "komentar": [{"platform": c.platform, "teks": c.teks, "sentimen": c.sentimen} for c in komentar]}


def _klasemen(s, klien_id: int, tanggal: str) -> dict | None:
    from app.models import AkunSosmed, SosmedPosting

    try:
        r = rating_opd(s, klien_id)
    except Exception:
        return None
    bernilai = [o for o in r["opd"] if o["skor"] is not None]
    if not bernilai:
        return None
    kemarin = (
        s.query(SosmedPosting).join(AkunSosmed, AkunSosmed.id == SosmedPosting.akun_id)
        .filter(AkunSosmed.klien_id == klien_id, SosmedPosting.waktu >= parse_iso(tanggal + "T00:00:00+07:00"))
        .count()
    )
    return {
        "atas": bernilai[:6], "bawah": [o for o in bernilai if o["nilai"] in ("D", "E")][-4:][::-1],
        "bernilai": len(bernilai), "total": len(r["opd"]),
        "tanpa_akun": sum(1 for o in r["opd"] if not o["jumlah_akun"]),
        "belum_terbaca": sum(1 for o in r["opd"] if o["jumlah_akun"] and o["skor"] is None),
        "kemarin": kemarin,
    }


def bangun_html(klien: Klien, items: list[dict], t_berita, t_edisi, nomor: str, sosmed, klasemen,
                media: dict | None = None) -> str:
    media = media or {}

    def foto(i: dict, kelas: str = "") -> str:
        m = media.get(i.get("id")) or {}
        if not m.get("gambar_berkas"):
            return ""
        from app.services.media_enrich import gambar_data_uri

        uri = gambar_data_uri(m["gambar_berkas"])
        if not uri:
            return ""
        return (
            f"<figure class='foto {kelas}'><img src='{uri}' alt=''>"
            f"<figcaption>Foto: {_e(m.get('sumber') or i.get('media') or 'media daring')}</figcaption></figure>"
        )
    neg = [i for i in items if i["sentimen"] == "negatif"]
    pos = [i for i in items if i["sentimen"] == "positif"]
    lain = [i for i in items if i["sentimen"] not in ("negatif", "positif")]
    utama = _pilih_utama(items)
    inti = {id(utama)} if utama else set()
    if utama:
        # sorotan: maksimal 2 — negatif terdesak dari topik BERBEDA, lalu satu kabar baik;
        # sisanya tetap masuk rubrik (Perlu Diwaspadai / Kabar Baik) agar koran tetap berisi.
        topik_pakai = {utama["topik"]}
        sorotan = []
        for i in sorted([x for x in neg if x is not utama], key=lambda x: (-(x.get("urgensi") or 0), -len(x["lead"]))):
            if i["topik"] not in topik_pakai and len(sorotan) < 2:
                sorotan.append(i)
                topik_pakai.add(i["topik"])
        for i in pos:
            if i is not utama and i["topik"] not in topik_pakai and len(sorotan) < 3:
                sorotan.append(i)
                topik_pakai.add(i["topik"])
    else:
        sorotan = []
    inti.update(id(x) for x in sorotan)
    neg = sorted([i for i in neg if id(i) not in inti], key=lambda i: (-(i.get("urgensi") or 0), i["judul_bersih"]))
    pos = [i for i in pos if id(i) not in inti]
    lain = [i for i in lain if id(i) not in inti]
    kec = Counter(i["lokasi"] for i in items if i["lokasi"]).most_common(5)
    opd = Counter(i["opd"] for i in items if i["opd"] and i["opd"] != "Lintas OPD").most_common(5)
    media_top = Counter(i["media"] for i in items if i["media"]).most_common(4)

    def tgl_panjang(d):
        return f"{HARI_ID[d.weekday()]}, {d.day} {BULAN[d.month]} {d.year}"

    def kabar(i: dict, tanda: str = "") -> str:
        tempat = f" · {_e(i['lokasi'])}" if i["lokasi"] else ""
        return (
            f"<article class='kabar'><h4>{tanda}{_e(_potong(i['judul_bersih'], 140))}</h4>"
            + (f"<p>{_e(_potong(i['lead'], 230))}</p>" if i["lead"] else "")
            + f"<div class='asal'>{_e(i['media'] or 'media daring')}{tempat} · <span>{_e(i['topik'] or '')}</span></div></article>"
        )

    def rubrik(judul: str, sub: str, daftar: list[dict], tanda: str = "", batas: int = 12) -> str:
        if not daftar:
            return ""
        lebih = len(daftar) - batas
        isi = [kabar(i, tanda) for i in daftar[:batas]]
        return (
            f"<section class='rubrik'><div class='buka'><h3>{_e(judul)}</h3><div class='sub'>{_e(sub)}</div>{isi[0]}</div>"
            + "".join(isi[1:])
            + (f"<div class='lebih'>…dan {lebih} kabar lain di dasbor SIGAP.</div>" if lebih > 0 else "")
            + "</section>"
        )

    H = [f"<!DOCTYPE html><html lang='id'><head><meta charset='utf-8'><title>Kabar Pagi {t_edisi.isoformat()}</title>",
         f"<style>{CSS}</style></head><body>"]
    logo = ""
    from app.services.reports import logo_data_uri

    if logo_data_uri():
        logo = f"<img src='{logo_data_uri()}' alt=''>"
    H.append(
        f"<header class='kepala'><div class='atas'><span>Edisi {tgl_panjang(t_edisi)}</span><span>No. {nomor}</span>"
        f"<span>Untuk kalangan terbatas</span></div>"
        f"<div class='nama'>{logo}<h1>Kabar Pagi</h1><div class='nama-sub'>PASURUAN</div></div>"
        f"<div class='bawah'><span>{_e(klien.nama)}</span><span>Rangkuman berita {tgl_panjang(t_berita)}</span>"
        f"<span>Disusun SIGAP</span></div></header>"
    )
    topik2 = Counter(i["topik"] for i in items if i["topik"] and i["topik"] != "Umum").most_common(2)
    nada = "cenderung panas" if len(neg) > len(pos) * 1.5 else ("cukup adem" if len(pos) >= len(neg) else "campur aduk")
    pembuka = (
        f"Ada {len(items)} berita tentang Kabupaten Pasuruan kemarin. Suasananya {nada}: "
        f"{len(neg)} bernada negatif, {len(pos)} positif. Yang paling banyak dibicarakan: "
        + (" dan ".join(f"{t} ({j})" for t, j in topik2) if topik2 else "beragam topik")
        + "." if items else "Kemarin terbilang sepi: tidak ada berita tentang Kabupaten Pasuruan yang tertangkap."
    )
    H.append(f"<p class='pembuka'>{_e(pembuka)}</p>")
    if utama:
        gbr_utama = foto(utama, "besar")
        H.append(
            f"<section class='utama{' bergambar' if gbr_utama else ''}'><div class='teks'><div class='label'>Berita Utama"
            + (" · perlu perhatian" if utama["sentimen"] == "negatif" else "")
            + f"</div><h2>{_e(_potong(utama['judul_bersih'], 160))}</h2>"
            + (f"<p class='lead'>{_e(_potong(utama['lead'], 520))}</p>" if utama["lead"] else "")
            + f"<div class='asal'>{_e(utama['media'] or '')}"
            + (f" · {_e(utama['lokasi'])}" if utama["lokasi"] else "")
            + f" · {_e(utama['topik'] or '')}</div></div>{gbr_utama}</section>"
        )
    if sorotan:
        H.append("<section class='sorotan'><h3>Sorotan Kemarin</h3><div class='sorotan-grid'>"
                 + "".join(
                     f"<article class='inti'>{foto(i)}<div class='tag'>{_e(('Perlu perhatian · ' if i['sentimen'] == 'negatif' else 'Kabar baik · ' if i['sentimen'] == 'positif' else '') + (i['topik'] or ''))}</div>"
                     f"<h4>{_e(_potong(i['judul_bersih'], 120))}</h4>"
                     + (f"<p>{_e(_potong(i['lead'], 300))}</p>" if i["lead"] else "")
                     + f"<div class='asal'>{_e(i['media'] or '')}"
                     + (f" · {_e(i['lokasi'])}" if i["lokasi"] else "")
                     + "</div></article>"
                     for i in sorotan)
                 + "</div></section>")
    if sosmed:
        ramai = sorted(sosmed["publik"], key=lambda p: -(p["interaksi"] + (p["tayang"] or 0) / 20))[:3]
        nama_akun = lambda p: "akun warga" if p["jenis_akun"] == "warga" else ("@" + p["akun"] if p["akun"] else "akun publik")  # noqa: E731
        kiri = "".join(
            f"<article class='ms'><div class='tag'>{_e(PLAT.get(p['platform'], p['platform']))} · {_e(nama_akun(p))}</div>"
            f"<p>{_e(_potong((p['teks'] or '').replace(chr(10), ' '), 230))}</p>"
            f"<div class='asal'>{p['interaksi']:,} interaksi · nada {_e(p['sentimen'] or 'netral')}</div></article>".replace(",", ".")
            for p in ramai
        ) or "<p class='kosong'>Tidak ada percakapan publik yang tercatat.</p>"

        def layak(c):
            t = (c["teks"] or "").strip()
            huruf = sum(ch.isalpha() for ch in t)
            return 15 <= len(t) <= 400 and "http" not in t and "www." not in t and huruf >= len(t) * 0.6

        kom = sorted([c for c in sosmed["komentar"] if layak(c)], key=lambda c: c["sentimen"] != "negatif")
        kutipan = "".join(
            f"<blockquote>“{_e(_potong(c['teks'], 120))}”<span>— warganet, {_e(PLAT.get(c['platform'], c['platform']))}</span></blockquote>"
            for c in kom[:3]
        )
        aktif = Counter((p["opd"] or p["akun"]) for p in sosmed["resmi"]).most_common(4)
        neg_n = sum(1 for p in sosmed["publik"] if p["sentimen"] == "negatif")
        H.append(
            "<section class='sosmed'><h3>Dari Media Sosial</h3><div class='sosmed-grid'><div>"
            "<div class='sub'>ramai diperbincangkan kemarin</div>" + kiri + "</div>"
            "<aside class='kotak warganet'><h3>Suara Warganet</h3>"
            f"<table class='sent'><tr><td>Posting publik</td><td>{len(sosmed['publik'])}</td></tr>"
            f"<tr><td>…bernada negatif</td><td>{neg_n}</td></tr>"
            f"<tr><td>Komentar warga</td><td>{len(sosmed['komentar'])}</td></tr>"
            f"<tr><td>Posting akun resmi</td><td>{len(sosmed['resmi'])}</td></tr></table>{kutipan}"
            + ("<h4>Akun resmi yang aktif</h4><ol>"
               + "".join(f"<li>{_e(_potong(a, 70))} <b>{n}</b></li>" for a, n in aktif) + "</ol>" if aktif else "")
            + "</aside></div></section>"
        )
    maks = max(len(neg), len(pos), len(lain), 1)
    bar = lambda v: f"<span class='btg'><i style='width:{max(2, round(100 * v / maks))}px'></i></span>"  # noqa: E731
    angka = (
        "<aside class='kotak'><h3>Angka Kemarin</h3>"
        f"<div class='besar'>{len(items)}<span>berita</span></div>"
        f"<table class='sent'><tr><td>Negatif</td><td>{bar(len(neg))}</td><td>{len(neg)}</td></tr>"
        f"<tr><td>Positif</td><td>{bar(len(pos))}</td><td>{len(pos)}</td></tr>"
        f"<tr><td>Lainnya</td><td>{bar(len(lain))}</td><td>{len(lain)}</td></tr></table>"
        "<h4>Kecamatan paling disebut</h4><ol>" + ("".join(f"<li>{_e(k)} <b>{n}</b></li>" for k, n in kec) or "<li>belum ada yang terpetakan</li>") + "</ol>"
        "<h4>OPD paling disorot</h4><ol>" + ("".join(f"<li>{_e(k)} <b>{n}</b></li>" for k, n in opd) or "<li>—</li>") + "</ol>"
        "<h4>Media paling rajin</h4><ol>" + ("".join(f"<li>{_e(_potong(k, 34))} <b>{n}</b></li>" for k, n in media_top) or "<li>—</li>") + "</ol></aside>"
    )
    kl = ""
    if klasemen:
        baris = "".join(
            f"<tr><td>{o.get('peringkat', '-')}</td><td>{_e(_potong(o['nama'], 34))}</td><td>{o['nilai']}</td><td>{o['skor']:g}</td></tr>"
            for o in klasemen["atas"]
        )
        bawah = "".join(f"<li>{_e(_potong(o['nama'], 34))} <b>{o['nilai']}</b></li>" for o in klasemen["bawah"])
        kl = (
            "<aside class='kotak klasemen'><h3>Klasemen Sosmed OPD</h3>"
            "<div class='ket'>keaktifan akun resmi, 30 hari terakhir</div>"
            f"<table><tr><th>#</th><th>OPD</th><th>Nilai</th><th>Skor</th></tr>{baris}</table>"
            + (f"<h4>Perlu didorong</h4><ol>{bawah}</ol>" if bawah else "")
            + f"<h4>Kemarin</h4><p>{klasemen['kemarin']} akun resmi OPD memposting.</p>"
            f"<p class='catatan'>Baru {klasemen['bernilai']} dari {klasemen['total']} OPD yang ternilai; "
            f"{klasemen['belum_terbaca']} punya akun tapi datanya belum terbaca, {klasemen['tanpa_akun']} belum punya akun.</p></aside>"
        )
    H.append("<div class='kolom'>" + angka + kl
             + rubrik("Perlu Diwaspadai", "berita bernada negatif — paling mendesak dulu", neg, "■ ")
             + rubrik("Kabar Baik", "capaian, apresiasi, dan hal-hal yang bikin senyum", pos)
             + rubrik("Kabar Lainnya", "pengumuman, kegiatan, dan berita netral", lain, "", batas=10)
             + "</div>")
    H.append(
        f"<footer class='kaki'>Kabar Pagi disusun otomatis oleh SIGAP dari {len(items)} berita yang terbit "
        f"{tgl_panjang(t_berita)}. Nada berita dinilai mesin dan dapat dikoreksi analis; bukan dokumen resmi.</footer>"
        "</body></html>"
    )
    return "".join(H)


CSS = """
@page{size:A4;margin:12mm 12mm 14mm}
*{box-sizing:border-box}
body{margin:0;color:#111;background:#fff;font-family:'Times New Roman','Liberation Serif',Georgia,'DejaVu Serif',serif;font-size:10.4pt;line-height:1.38}
.kepala{text-align:center;border-bottom:3px double #111;padding-bottom:5px;margin-bottom:8px}
.kepala .atas,.kepala .bawah{display:flex;justify-content:space-between;font-size:8.3pt;letter-spacing:.06em;text-transform:uppercase}
.kepala .atas{border-bottom:1px solid #111;padding-bottom:3px}
.kepala .bawah{border-top:1px solid #111;padding-top:3px;margin-top:4px}
.kepala .nama{position:relative;padding:4px 0 2px}
.kepala img{position:absolute;left:0;top:8px;width:46px;height:46px;object-fit:contain;filter:grayscale(1)}
.kepala h1{margin:0;font-size:40pt;line-height:1;font-weight:700;font-variant:small-caps}
.nama-sub{font-size:10pt;letter-spacing:.55em;font-weight:700}
.pembuka{font-style:italic;font-size:11pt;margin:2px 0 8px;text-align:center}
.utama{border-bottom:1px solid #111;padding-bottom:8px;margin-bottom:9px}
.utama.bergambar{display:grid;grid-template-columns:1.25fr 1fr;gap:14px;align-items:start}
.foto{margin:0;break-inside:avoid}
.foto img{display:block;width:100%;object-fit:cover;filter:grayscale(1) contrast(1.08);border:1px solid #111}
.foto.besar img{height:62mm}
.foto figcaption{font-size:7.4pt;font-style:italic;text-align:right;margin-top:2px}
.sorotan{border-bottom:3px double #111;padding-bottom:8px;margin-bottom:9px}
.sorotan h3{margin:0 0 6px;font-size:13pt;text-transform:uppercase;border-bottom:1px solid #111;padding-bottom:2px}
.sorotan-grid{display:grid;grid-template-columns:1fr 1fr;gap:9px 16px}
.inti{break-inside:avoid;border-bottom:1px dotted #111;padding-bottom:6px}
.inti .foto img{height:36mm}
.inti .tag{font-size:7.4pt;text-transform:uppercase;margin-top:4px;font-weight:700}
.inti h4{margin:1px 0 3px;font-size:11.6pt;line-height:1.18}
.inti p{margin:0 0 2px;font-size:9.6pt;text-align:justify}
.utama .label{font-size:8.3pt;letter-spacing:.14em;text-transform:uppercase;font-weight:700;border-bottom:1px solid #111;display:inline-block;margin-bottom:4px}
.utama h2{font-size:22pt;line-height:1.08;margin:2px 0 6px;font-weight:700}
.utama .lead{font-size:11.5pt;margin:0 0 4px;text-align:justify}
.sosmed{border-bottom:3px double #111;padding-bottom:8px;margin-bottom:9px}
.sosmed>h3{margin:0 0 4px;font-size:13pt;text-transform:uppercase;border-bottom:1px solid #111;padding-bottom:2px}
.sosmed-grid{display:grid;grid-template-columns:1.6fr 1fr;gap:16px}
.sosmed .sub{font-style:italic;font-size:8.5pt;margin-bottom:5px}
.ms{border-bottom:1px dotted #111;padding-bottom:5px;margin-bottom:6px}
.ms .tag{font-size:7.6pt;text-transform:uppercase;font-weight:700}
.ms p{margin:2px 0;font-size:9.8pt;text-align:justify}
.warganet blockquote{margin:6px 0 0;padding-left:7px;border-left:2px solid #111;font-style:italic;font-size:9.4pt}
.warganet blockquote span{display:block;font-style:normal;font-size:7.6pt}
.kotak{break-inside:avoid;border:1.5px solid #111;padding:7px 8px;margin-bottom:10px}
.kotak h3{margin:0 0 4px;font-size:11pt;text-transform:uppercase;border-bottom:1px solid #111}
.kotak h4{margin:7px 0 2px;font-size:8.6pt;text-transform:uppercase}
.kotak .besar{font-size:28pt;font-weight:700;line-height:1}
.kotak .besar span{font-size:9pt;font-weight:400;margin-left:4px;text-transform:uppercase}
.kotak table{width:100%;border-collapse:collapse;font-size:9pt;margin-top:4px}
.kotak td{padding:1px 0}
.kotak td:last-child{text-align:right;font-weight:700;width:22px}
.btg{display:inline-block;height:7px;border:1px solid #111;width:102px;vertical-align:middle}
.btg i{display:block;height:100%;background:#111}
.kotak ol{margin:0;padding-left:16px;font-size:9pt}
.klasemen table{width:100%;border-collapse:collapse;font-size:9pt}
.klasemen th{border-bottom:1px solid #111;font-size:7.6pt;text-transform:uppercase;text-align:left}
.klasemen td{padding:2px;border-bottom:1px dotted #111}
.klasemen td:first-child{width:14px;font-weight:700}
.klasemen td:nth-child(3){font-weight:700;text-align:center;width:28px}
.klasemen td:last-child{text-align:right;width:30px}
.klasemen .ket{font-style:italic;font-size:8.2pt;margin-bottom:3px}
.klasemen .catatan{font-style:italic;font-size:7.8pt;margin-top:5px}
.kolom{columns:3;column-gap:16px;column-rule:1px solid #111}
.rubrik h3{margin:0;font-size:13pt;text-transform:uppercase;border-top:3px solid #111;padding-top:2px}
.rubrik .sub{font-style:italic;font-size:8.5pt;border-bottom:1px solid #111;padding-bottom:3px;margin-bottom:5px}
.kabar{break-inside:avoid;margin:0 0 7px;padding-bottom:6px;border-bottom:1px dotted #111}
.kabar h4{margin:0 0 2px;font-size:10.6pt;line-height:1.2}
.kabar p{margin:0 0 2px;text-align:justify;font-size:9.6pt}
.asal{font-size:8.2pt;font-style:italic}
.asal span{font-style:normal;text-transform:uppercase;font-size:7.6pt}
.lebih{font-style:italic;font-size:8.6pt;margin-bottom:8px}
.kaki{margin-top:10px;border-top:3px double #111;padding-top:4px;font-size:7.8pt;font-style:italic;text-align:center}
"""


def buat(s, klien: Klien, tanggal_berita=None) -> dict:
    from app.services.reports import cetak_pdf

    if isinstance(tanggal_berita, str):
        # pemanggil (API/CLI/penjadwal) boleh mengirim "2026-11-26"; dulu ini TypeError
        tanggal_berita = date.fromisoformat(tanggal_berita[:10])
    t_edisi = wib(now_utc()).date() if tanggal_berita is None else tanggal_berita + timedelta(days=1)
    t_berita = tanggal_berita or (t_edisi - timedelta(days=1))
    items = _berita_kemarin(s, klien.id, t_berita.isoformat())
    sosmed = _sosmed_kemarin(s, klien.id, t_berita.isoformat())
    klasemen = _klasemen(s, klien.id, t_berita.isoformat())
    nomor = f"{t_edisi.timetuple().tm_yday:03d}/{t_edisi.year}"
    folder = DIR_KORAN / klien.kode
    folder.mkdir(parents=True, exist_ok=True)
    dasar = folder / f"kabar-pagi-{t_edisi.isoformat()}"
    # pengaya foto/deskripsi untuk berita inti (utama + sorotan); gagal tidak boleh membatalkan koran
    media: dict = {}
    try:
        utama = _pilih_utama(items)
        if utama:
            from app.services.media_enrich import perkaya_daftar

            calon = [utama] + [x for x in items if x is not utama][:8]
            media = perkaya_daftar([{"id": x["id"], "tautan": x["tautan"]} for x in calon])
    except Exception as e:  # pragma: no cover
        log.warning("pengaya media koran gagal (koran tetap terbit): %s", str(e)[:120])
    dasar.with_suffix(".html").write_text(
        bangun_html(klien, items, t_berita, t_edisi, nomor, sosmed, klasemen, media), encoding="utf-8")
    pdf, galat = cetak_pdf(dasar.with_suffix(".html"), dasar.with_suffix(".pdf"))
    # retensi (perbaiki B10: hapus berpasangan .html+.pdf dengan aman)
    from app.services.settings import ambang

    retensi = int(ambang(s).get("retensi_koran", 45))
    lama = sorted(p for p in folder.glob("kabar-pagi-*"))
    for p in lama[: -2 * retensi] if len(lama) > 2 * retensi else []:
        p.unlink(missing_ok=True)
    return {
        "pdf": str(pdf) if pdf else None, "galat": galat, "jumlah": len(items),
        "tanggal_berita": t_berita.isoformat(), "tanggal_edisi": t_edisi.isoformat(),
        "negatif": sum(1 for i in items if i["sentimen"] == "negatif"),
        "utama": (_pilih_utama(items) or {}).get("judul_bersih"),
    }


def jalankan(s, kode: str | None = None, kirim: bool = False) -> None:
    from app.core.audit import catat_audit
    from app.services.notifier import kirim_telegram_dokumen

    q = s.query(Klien).filter(Klien.aktif.is_(True))
    if kode:
        q = q.filter(Klien.kode == kode)
    for k in q.all():
        h = buat(s, k)
        log.info("%s · edisi %s · %d berita · %s", k.kode, h["tanggal_edisi"], h["jumlah"], h["pdf"] or h["galat"])
        tujuan = [x.strip() for x in (k.koran_telegram or "").replace(";", ",").split(",") if x.strip()]
        if not kirim or not h["pdf"]:
            continue
        if not tujuan:
            log.info("%s: tujuan Telegram koran belum diatur — PDF hanya disimpan", k.kode)
            continue
        caption = (
            f"Kabar Pagi {h['tanggal_edisi']} — rangkuman {h['jumlah']} berita kemarin "
            f"({h['negatif']} berita negatif). Klasemen sosmed OPD di dalam."
        )
        for chat in tujuan:
            try:
                kirim_telegram_dokumen(chat, h["pdf"], caption)
                catat_audit(s, "jadwal", "koran_terkirim", k.kode, None, f"telegram …{chat[-4:]}", "")
            except Exception as e:
                catat_audit(s, "jadwal", "koran_gagal", k.kode, None, str(e)[:200], "")
                log.error("GAGAL kirim ke …%s: %s", chat[-4:], e)
        s.commit()
