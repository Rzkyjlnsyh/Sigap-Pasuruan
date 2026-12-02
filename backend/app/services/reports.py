"""Laporan PDF berkop (harian/mingguan/bulanan) via WeasyPrint.

Perbaiki dari repo lama:
  * tanpa dependensi Chrome — WeasyPrint CSS paged-media (di Windows dev, fallback HTML);
  * CVE-2024-28184: `url_fetcher` custom memblokir SEMUA sumber daya eksternal —
    logo disematkan sebagai data-URI dari berkas lokal;
  * bug B1 (APP undefined) tidak mungkin terulang — path ditangani satu tempat.
"""
from __future__ import annotations

import base64
import html
import logging
import os
from collections import Counter
from datetime import timedelta
from pathlib import Path

from app.config import DATA_DIR
from app.db import now_utc, wib
from app.models import Laporan
from app.services.settings import ambang

log = logging.getLogger("sigap.reports")

ROMAWI = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
BULAN = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
         "Agustus", "September", "Oktober", "November", "Desember"]
DIR_PDF = DATA_DIR / "laporan"
DIR_HTML = DATA_DIR / "laporan" / "html"

_e = html.escape


def tgl_indo(iso: str) -> str:
    try:
        y, m, d = iso.split("-")
        return f"{int(d)} {BULAN[int(m)]} {int(y)}"
    except (ValueError, IndexError):
        return iso or "-"


def _url_fetcher_aman(url: str):
    """Blokir semua pengambilan sumber daya jaringan saat render PDF (hardening WeasyPrint)."""
    if url.startswith("data:"):
        return default_url_fetcher(url)  # data-URI (logo) diizinkan
    raise ValueError(f"sumber daya eksternal diblokir: {url[:80]}")


try:
    from weasyprint import HTML as WeasyHTML
    from weasyprint.default_url_fetcher import default_url_fetcher

    WEASYPRINT_ADA = os.name != "nt"  # di Windows butuh GTK; produksi = Linux/Docker
except (ImportError, OSError):  # OSError = GTK tidak terpasang (WeasyPrint melempar ini saat import)  # pragma: no cover
    WeasyHTML = None
    default_url_fetcher = None
    WEASYPRINT_ADA = False


def logo_data_uri() -> str:
    p = DATA_DIR / "logo-pasuruan.png"
    if not p.exists():
        # fallback ke logo di repo asli bila ada
        alt = DATA_DIR.parent / "repo-original" / "app" / "assets" / "logo-pasuruan.png"
        if alt.exists():
            p = alt
        else:
            return ""
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")


def cetak_pdf(html_path: Path, pdf_path: Path) -> tuple[Path | None, str | None]:
    if not WEASYPRINT_ADA:
        return None, "WeasyPrint tidak tersedia (dev Windows) — HTML tersimpan, PDF dibuat di server produksi"
    try:
        WeasyHTML(filename=str(html_path), url_fetcher=_url_fetcher_aman).write_pdf(str(pdf_path))
        if pdf_path.exists() and pdf_path.stat().st_size > 1000:
            return pdf_path, None
        return None, "PDF kosong/gagal dibuat"
    except Exception as e:  # pragma: no cover
        return None, str(e)[:200]


def data_periode(s, klien_id: int | None, awal: str, akhir: str) -> list[dict]:
    from sqlalchemy import select

    from app.models import Artikel, ArtikelKlien, Mention

    q = (
        select(Artikel, Mention)
        .join(Mention, Mention.artikel_id == Artikel.id)
        .where(Artikel.tanggal >= awal, Artikel.tanggal <= akhir)
        .order_by(Artikel.tanggal.desc())
    )
    if klien_id:
        q = q.join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id).where(ArtikelKlien.klien_id == klien_id)
    return [dict(artikel=a, mention=m) for a, m in s.execute(q).all()]


def _konteks(baris: list[dict]) -> list[dict]:
    """Ratakan baris untuk perhitungan ringkasan (khusus kabupaten)."""
    out = []
    for r in baris:
        a, m = r["artikel"], r["mention"]
        if m.wilayah_jenis == "Kota":
            continue
        out.append({
            "judul": a.judul, "tautan": a.tautan, "media": a.media, "tanggal": a.tanggal,
            "ringkas": a.ringkas, "topik": m.topik, "opd": m.opd, "sentimen": m.sentimen,
            "urgensi": m.urgensi, "lokasi": m.lokasi, "presisi": m.presisi,
            "ringkas_ai": m.ringkas_ai, "model": m.model,
        })
    return out


def isu_prioritas(kab: list[dict], min_item: int = 2, kritis_urgensi: int = 4) -> list[dict]:
    kel: dict[str, list[dict]] = {}
    for b in kab:
        kel.setdefault(b["topik"], []).append(b)
    isu = []
    for topik, isi in kel.items():
        if len(isi) < min_item:
            continue
        neg = [i for i in isi if i["sentimen"] == "negatif"]
        kritis = [i for i in neg if (i["urgensi"] or 0) >= kritis_urgensi]
        isu.append({
            "topik": topik, "opd": isi[0]["opd"], "jumlah": len(isi), "negatif": len(neg),
            "kritis": len(kritis), "terbaru": max(i["tanggal"] for i in isi),
            "tingkat": "KRITIS" if kritis else ("PERHATIAN" if len(neg) >= 2 else "PANTAU"),
            "contoh": sorted(neg, key=lambda x: (-(x["urgensi"] or 0), x["tanggal"]))[:3],
        })
    isu.sort(key=lambda x: (-x["kritis"] * 3 - x["negatif"], -x["jumlah"]))
    return isu


def grafik_harian_svg(kab: list[dict], awal: str, akhir: str) -> str:
    from datetime import date

    hari: list[str] = []
    try:
        d = date.fromisoformat(awal)
        end = date.fromisoformat(akhir)
        while d <= end:
            hari.append(d.isoformat())
            d += timedelta(days=1)
    except ValueError:
        hari = sorted({b["tanggal"] for b in kab if b["tanggal"]})
    hari = hari[-62:]
    jum = Counter(b["tanggal"] for b in kab if b["tanggal"])
    neg = Counter(b["tanggal"] for b in kab if b["tanggal"] and b["sentimen"] == "negatif")
    maks = max([jum.get(h, 0) for h in hari] + [1])
    W, H, pad = 900, 200, 40
    lebar = max(3.0, (W - 2 * pad) / max(1, len(hari)) - 3)
    bagian = []
    for t in range(0, maks + 1, max(1, int(round(maks / 4.0)) or 1)):
        y = H - pad - t / maks * (H - 2 * pad)
        bagian.append(f'<line x1="{pad}" y1="{y:.1f}" x2="{W - pad}" y2="{y:.1f}" stroke="#e6ece9"/>')
        bagian.append(f'<text x="{pad - 4}" y="{y + 3:.1f}" font-size="9" fill="#8a9a92" text-anchor="end">{t}</text>')
    for i, h in enumerate(hari):
        x = pad + i * ((W - 2 * pad) / max(1, len(hari)))
        t = jum.get(h, 0) / maks * (H - 2 * pad)
        n = neg.get(h, 0) / maks * (H - 2 * pad)
        if t > 0:
            bagian.append(f'<rect x="{x:.1f}" y="{H - pad - t:.1f}" width="{lebar:.1f}" height="{t:.1f}" fill="#1f6f4a" opacity="0.75"/>')
        if n > 0:
            bagian.append(f'<rect x="{x:.1f}" y="{H - pad - n:.1f}" width="{lebar:.1f}" height="{n:.1f}" fill="#b3261e" opacity="0.85"/>')
    label = ""
    for i, h in enumerate(hari):
        if len(hari) > 20 and i % 3:
            continue
        x = pad + i * ((W - 2 * pad) / max(1, len(hari)))
        label += f'<text x="{x + lebar / 2:.1f}" y="{H - pad + 12}" font-size="9" fill="#555" text-anchor="middle">{h[8:10]}/{h[5:7]}</text>'
    return (
        f'<svg viewBox="0 0 {W} {H}" width="100%" style="max-width:900px">'
        f'<line x1="{pad}" y1="{H - pad}" x2="{W - pad}" y2="{H - pad}" stroke="#b9c9c1"/>'
        + "".join(bagian) + label + "</svg>"
    )


def bangun_html(s, jenis: str, awal: str, akhir: str, amb: dict, judul_periode: str) -> str:
    baris = data_periode(s, None, awal, akhir)
    kab = _konteks(baris)
    c = Counter(b["sentimen"] for b in kab)
    total = len(kab)
    isu = isu_prioritas(kab, int(amb.get("isu_min_item", 2)), int(amb.get("alert_urgensi_min", 4)))
    lok = sum(1 for b in kab if b["lokasi"])
    ai_n = sum(1 for b in kab if b["model"])
    from app.models import Sumber

    sumber_aktif = s.query(Sumber).filter(Sumber.aktif.is_(True)).count()
    kategori_n = len(amb.get("_kategori_n", [])) or 21
    now = wib(now_utc())

    kpi = [
        ("", total, "berita kabupaten"), ("merah", c.get("negatif", 0), "berita negatif"),
        ("merah", sum(1 for b in kab if b["sentimen"] == "negatif" and (b["urgensi"] or 0) >= 4), "perlu tindak lanjut"),
        ("", c.get("positif", 0), "berita positif"),
        ("", f"{round(100.0 * lok / max(1, total), 1)}%", "terpetakan lokasi"),
        ("", len(isu), "klaster isu"),
    ]
    H = [
        "<!DOCTYPE html><html lang='id'><head><meta charset='utf-8'>",
        f"<title>Laporan {jenis.title()} — {judul_periode}</title>",
        f"<style>{_CSS}</style></head><body>",
    ]
    logo = logo_data_uri()
    img_logo = f"<img src='{logo}' alt='logo'>" if logo else ""
    H.append(
        f"<div class='kop'>{img_logo}"
        f"<div><div class='instansi'>{_e(amb.get('instansi', 'Pemerintah Kabupaten Pasuruan'))}</div>"
        f"<div class='sub'>{_e(amb.get('kop_baris2', ''))}</div>"
        "<div class='alamat'>SIGAP — Sistem Informasi Gangguan &amp; Aspirasi Publik · pemantauan isu publik lintas kanal"
        + (f" · {_e(amb['kop_alamat'])}" if amb.get("kop_alamat") else "")
        + (f" · {_e(amb['kop_kontak'])}" if amb.get("kop_kontak") else "")
        + "</div></div></div>"
    )
    H.append(f"<h1>LAPORAN PEMANTAUAN ISU PUBLIK — {jenis.upper()}</h1>")
    nomor = f"{amb.get('kop_nomor_awal', '001')}/SIGAP-{jenis[:3].upper()}/{ROMAWI[now.month]}/{now.year}"
    H.append(f"<div class='no-dok'>Nomor dokumen: {_e(nomor)}</div>")
    H.append(
        f"<div class='periode'>Periode {tgl_indo(awal)} s.d. {tgl_indo(akhir)} · disusun "
        f"{now.strftime('%d %b %Y %H:%M')} WIB</div>"
    )
    H.append("<div class='kotak'>")
    for kelas, angka, label in kpi:
        H.append(f"<div class='kpi {kelas}'><b>{_e(str(angka))}</b><span>{_e(label)}</span></div>")
    H.append("</div>")

    H.append("<h2>1. Ringkasan eksekutif</h2>")
    H.append(
        f"<p>Pada periode {tgl_indo(awal)} sampai {tgl_indo(akhir)} terhimpun <b>{total} berita</b> terkait "
        f"Kabupaten Pasuruan dari {sumber_aktif} sumber aktif. Sentimen: "
        f"<span class='neg'>{c.get('negatif', 0)} negatif ({round(100.0 * c.get('negatif', 0) / max(1, total), 1)}%)</span>, "
        f"{c.get('netral', 0)} netral, <span class='pos'>{c.get('positif', 0)} positif</span>. "
        f"Sebanyak {lok} berita sudah terpetakan sampai kecamatan/desa, dan {len(isu)} klaster isu "
        f"memerlukan perhatian OPD.</p>"
    )
    H.append("<h2>2. Sebaran harian berita &amp; berita negatif</h2>")
    H.append(grafik_harian_svg(kab, awal, akhir))

    H.append(
        "<h2>3. Isu prioritas dan penanggung jawab</h2>"
        "<table><tr><th style='width:26%'>Isu</th><th>OPD penanggung jawab</th><th class='n'>Berita</th>"
        "<th class='n'>Negatif</th><th class='n'>Kritis</th><th>Terbaru</th><th>Tingkat</th></tr>"
    )
    for i in isu[:14]:
        H.append(
            f"<tr><td>{_e(i['topik'])}</td><td>{_e(i['opd'])}</td><td class='n'>{i['jumlah']}</td>"
            f"<td class='n neg'>{i['negatif']}</td><td class='n'>{i['kritis']}</td>"
            f"<td>{tgl_indo(i['terbaru'])}</td><td><span class='tag {i['tingkat'].lower()}'>{i['tingkat']}</span></td></tr>"
        )
    H.append("</table>")

    H.append(
        "<h2>4. Berita negatif dengan urgensi tertinggi</h2>"
        "<table><tr><th style='width:38%'>Judul</th><th>Media</th><th>Tanggal</th><th>Topik</th>"
        "<th>Lokasi</th><th class='n'>Urgensi</th><th>Ringkasan AI</th></tr>"
    )
    neg_sorted = sorted(
        [b for b in kab if b["sentimen"] == "negatif"], key=lambda x: (-(x["urgensi"] or 0), x["tanggal"])
    )
    for b in neg_sorted[:16]:
        H.append(
            f"<tr><td class='truncate'>{_e(b['judul'])}</td><td>{_e(b['media'])}</td>"
            f"<td class='n'>{tgl_indo(b['tanggal'] or '')}</td><td>{_e(b['topik'])}</td>"
            f"<td>{_e((b['lokasi'] + ' (' + b['presisi'] + ')') if b['lokasi'] else '-')}</td>"
            f"<td class='n'>{b['urgensi'] or '-'}</td><td class='truncate'>{_e(b['ringkas_ai'] or (b['ringkas'] or '')[:150])}</td></tr>"
        )
    if not neg_sorted:
        H.append("<tr><td colspan='7'>Tidak ada berita bersentimen negatif pada periode ini.</td></tr>")
    H.append("</table>")

    H.append("<h2>5. Metodologi, transparansi AI, dan keterbatasan</h2>")
    H.append(
        "<div class='catatan'>"
        f"<b>Metode.</b> Berita dihimpun otomatis dari {sumber_aktif} sumber (RSS &amp; portal resmi) dua kali sehari. "
        f"Relevansi: artikel wajib cocok kata kunci pantauan. Duplikasi dibuang berdasarkan judul ternormalisasi. "
        f"Klasifikasi memakai taksonomi {kategori_n} kategori yang dapat diubah dari panel pengaturan. "
        f"Sentimen &amp; urgensi dinilai dua lapis: leksikon berbobot dan model bahasa {_e(str(amb.get('llm_model', '-')))} "
        f"untuk {ai_n} dari {total} berita. Lokasi dipetakan berjenjang T1 (POI) → T2 (desa) → T3 (kecamatan) → T4 (kabupaten saja).<br>"
        "<b>Keterbatasan.</b> (1) Sentimen otomatis dapat salah pada kalimat sindiran/kutipan — temuan krisis wajib "
        "diverifikasi manusia. (2) Angka lokasi hanya mencakup berita yang menyebut nama wilayah. "
        "(3) Penilaian per OPD bersifat pemberitaan, bukan penilaian kinerja resmi.</div>"
    )
    if amb.get("penanda_tangan"):
        H.append(
            f"<div class='ttd'><div>{_e(amb.get('kota_dokumen', 'Pasuruan'))}, {tgl_indo(now.date().isoformat())}</div>"
            f"<div>{_e(amb['penanda_tangan'])}</div><div class='nama'>(...................................)</div></div>"
        )
    H.append(
        f"<div class='kaki-tetap'><span>{_e(amb.get('instansi', ''))} · {_e(judul_periode)} · Nomor {_e(nomor)}</span>"
        "<span>Dokumen dihasilkan otomatis oleh SIGAP — bukan pengganti laporan resmi ber-tanda tangan</span></div>"
    )
    H.append("</body></html>")
    return "\n".join(H)


_CSS = """
@page { size: A4; margin: 14mm 12mm; }
* { box-sizing: border-box; }
body { font-family: 'Helvetica Neue', Arial, sans-serif; color: #14231c; font-size: 10.5px; line-height: 1.45; margin: 0; }
.kop { display: flex; align-items: center; gap: 14px; border-bottom: 2.5px solid #1f6f4a; padding-bottom: 8px; }
.kop img { width: 64px; height: auto; }
.kop .instansi { font-size: 15px; font-weight: 700; }
.kop .sub { font-size: 11px; color: #3c5a4b; }
.kop .alamat { font-size: 9px; color: #6b7d73; }
h1 { font-size: 14px; text-align: center; margin: 14px 0 2px; }
.no-dok { font-size: 10px; text-align: center; color: #4a5f55; }
.periode { text-align: center; font-size: 10px; color: #4a5f55; margin-bottom: 12px; }
h2 { font-size: 11.5px; margin: 14px 0 5px; color: #14503a; border-left: 3px solid #1f6f4a; padding-left: 7px; }
.kotak { display: flex; gap: 8px; margin: 8px 0 4px; }
.kpi { flex: 1; border: 1px solid #d7e2db; border-radius: 6px; padding: 7px 9px; background: #f6faf7; }
.kpi b { display: block; font-size: 16px; color: #14503a; }
.kpi.merah b { color: #b3261e; }
.kpi span { font-size: 8.5px; color: #5b7167; text-transform: uppercase; }
table { width: 100%; border-collapse: collapse; margin-top: 4px; }
th, td { border: 1px solid #d7e2db; padding: 3.5px 5px; text-align: left; vertical-align: top; }
th { background: #eef4f0; font-size: 9.5px; color: #14503a; }
td.n { text-align: right; white-space: nowrap; }
.tag { font-size: 8px; padding: 1px 5px; border-radius: 8px; font-weight: 700; }
.kritis { background: #fde7e5; color: #b3261e; }
.perhatian { background: #fdf1dd; color: #8a5a00; }
.pantau { background: #e9f0ff; color: #26478f; }
.neg { color: #b3261e; font-weight: 600; }
.pos { color: #14503a; font-weight: 600; }
.catatan { font-size: 9px; color: #4a5f55; background: #f6faf7; border: 1px dashed #cbdcd2; border-radius: 6px; padding: 8px 10px; }
.truncate { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.ttd { margin-top: 16px; width: 46%; margin-left: auto; font-size: 10px; }
.ttd .nama { margin-top: 46px; border-top: 1px solid #14231c; padding-top: 3px; }
.kaki-tetap { position: fixed; bottom: -8mm; left: 0; right: 0; font-size: 7.5px; color: #8a9a92;
              border-top: 1px solid #e3ece7; padding-top: 3px; display: flex; justify-content: space-between; }
"""


def periode(jenis: str, now=None) -> tuple[str, str, str]:
    now = now or wib(now_utc())
    if jenis == "harian":
        h = now.date().isoformat()
        return h, h, f"Harian {tgl_indo(h)}"
    if jenis == "mingguan":
        akhir = now.date()
        awal = akhir - timedelta(days=6)
        return awal.isoformat(), akhir.isoformat(), f"Mingguan {tgl_indo(awal.isoformat())} s.d. {tgl_indo(akhir.isoformat())}"
    if jenis == "bulanan":
        awal = now.date().replace(day=1)
        return awal.isoformat(), now.date().isoformat(), f"Bulanan {BULAN[now.month]} {now.year}"
    raise ValueError(f"jenis laporan tidak dikenal: {jenis}")


def buat(s, jenis: str, aktor: str = "sistem") -> dict:
    amb = ambang(s)
    awal, akhir, judul_periode = periode(jenis)
    teks = bangun_html(s, jenis, awal, akhir, amb, judul_periode)
    DIR_HTML.mkdir(parents=True, exist_ok=True)
    DIR_PDF.mkdir(parents=True, exist_ok=True)
    nama = f"{jenis}_{akhir if jenis != 'bulanan' else akhir[:7]}"
    hp = DIR_HTML / f"{nama}.html"
    hp.write_text(teks, encoding="utf-8")
    pp = DIR_PDF / f"{nama}.pdf"
    hasil, galat = cetak_pdf(hp, pp)
    row = (
        s.query(Laporan)
        .filter(Laporan.jenis == jenis, Laporan.periode_akhir == akhir, Laporan.periode_awal == awal)
        .first()
    )
    berkas = str(pp.relative_to(DATA_DIR)) if hasil else str(hp.relative_to(DATA_DIR))
    if row:
        row.berkas, row.judul, row.ukuran = berkas, judul_periode, (pp.stat().st_size if hasil else 0)
        row.dibuat, row.dibuat_oleh, row.catatan = now_utc(), aktor, galat
    else:
        s.add(Laporan(jenis=jenis, periode_awal=awal, periode_akhir=akhir, judul=judul_periode,
                      berkas=berkas, ukuran=(pp.stat().st_size if hasil else 0),
                      dibuat_oleh=aktor, catatan=galat))
    s.commit()
    return {"jenis": jenis, "periode": judul_periode, "html": str(hp), "pdf": str(hasil) if hasil else None, "galat": galat}


def pangkas(s, amb: dict) -> list[str]:
    """Simpan hanya N laporan terbaru per jenis (perbaiki B1: path dari DATA_DIR, bukan variabel lepas)."""
    dibuang = []
    for jenis in ("harian", "mingguan", "bulanan"):
        batas = int(amb.get(f"retensi_{jenis}", 14))
        baris = (
            s.query(Laporan)
            .filter(Laporan.jenis == jenis)
            .order_by(Laporan.periode_akhir.desc(), Laporan.id.desc())
            .all()
        )
        for r in baris[batas:]:
            try:
                p = DATA_DIR / r.berkas
                if r.berkas and p.exists():
                    p.unlink()
            except OSError:
                pass
            s.delete(r)
            dibuang.append(f"{jenis} {r.periode_akhir}")
    if dibuang:
        from app.core.audit import catat_audit

        catat_audit(s, "sistem", "pangkas_laporan", f"{len(dibuang)} berkas", None, ", ".join(dibuang)[:200])
    s.commit()
    return dibuang


def buat_semua(s, aktor: str = "sistem") -> list[dict]:
    amb = ambang(s)
    hasil = []
    for jenis in ("harian", "mingguan", "bulanan"):
        try:
            hasil.append(buat(s, jenis, aktor))
        except Exception as e:
            hasil.append({"jenis": jenis, "galat": str(e)[:160]})
    pangkas(s, amb)
    return hasil
