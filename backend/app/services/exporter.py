"""Ekspor data klien ke XLSX (openpyxl) / CSV — dengan proteksi injeksi rumus lengkap.

Perbaiki S12 (XLSX writer buatan sendiri) dan S13 (proteksi injeksi rumus sebagian):
sel yang diawali =, +, -, @, tab, atau CR diawali apostrof; CSV diberi BOM UTF-8.
"""
from __future__ import annotations

import csv
import io
from collections import Counter
from datetime import timedelta

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from app.db import iso_wib, now_utc, wib
from app.models import Klien, Koreksi

KOLOM = ["Tanggal", "Judul", "Media", "Topik", "OPD", "Sentimen", "Urgensi", "Lokasi", "Presisi",
         "Sumber label", "Tautan"]


def _aman_sel(v) -> object:
    """Netralkan injeksi rumus spreadsheet (OWASP: CSV Injection)."""
    s = str(v if v is not None else "")
    if s and (s[0] in ("=", "+", "-", "@", "\t", "\r") or s.startswith("\x00")):
        return "'" + s
    return v


def baris_klien(s, klien_id: int, hari: int = 30) -> list[list]:
    from sqlalchemy import select

    from app.models import Artikel, ArtikelKlien, Mention

    sejak = (wib(now_utc()).date() - timedelta(days=hari)).isoformat()
    kor: dict[int, dict[str, str]] = {}
    for r in s.query(Koreksi).filter(Koreksi.klien_id == klien_id).all():
        kor.setdefault(r.artikel_id, {})[r.medan] = r.nilai_baru
    out = []
    for a, m in (
        s.execute(
            select(Artikel, Mention)
            .join(Mention, Mention.artikel_id == Artikel.id)
            .join(ArtikelKlien, ArtikelKlien.artikel_id == Artikel.id)
            .where(ArtikelKlien.klien_id == klien_id, Artikel.tanggal >= sejak)
            .order_by(Artikel.tanggal.desc(), Artikel.id.desc())
        ).all()
    ):
        k = kor.get(a.id, {})
        out.append([
            a.tanggal or "", a.judul or "", a.media or "",
            k.get("topik", m.topik) or "", m.opd or "",
            k.get("sentimen", m.sentimen) or "",
            m.urgensi if m.urgensi is not None else "",
            k.get("lokasi", m.lokasi) or "", m.presisi or "",
            "koreksi analis" if k else ("AI" if m.model else "leksikon"),
            a.tautan or "",
        ])
    return out


def rekap_opd(baris: list[list]) -> list[list]:
    n, neg, pos = Counter(), Counter(), Counter()
    for b in baris:
        n[b[4]] += 1
        neg[b[4]] += b[5] == "negatif"
        pos[b[4]] += b[5] == "positif"
    return [[o, n[o], neg[o], pos[o], round(100.0 * neg[o] / n[o], 1)] for o, _ in n.most_common()]


def ke_csv(baris: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(KOLOM)
    for b in baris:
        w.writerow([_aman_sel(v) for v in b])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")   # BOM agar Excel baca UTF-8


def _tulis_xlsx(lembar: list[tuple[str, list[list], list[int]]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    kepala_font = Font(bold=True, color="FFFFFF")
    kepala_fill = PatternFill("solid", fgColor="1F6F4A")
    for nama, baris, lebar in lembar:
        ws = wb.create_sheet(nama[:31])
        for ri, row in enumerate(baris, 1):
            for ci, v in enumerate(row, 1):
                sel = ws.cell(row=ri, column=ci, value=_aman_sel(v))
                if ri == 1:
                    sel.font = kepala_font
                    sel.fill = kepala_fill
        for ci, w in enumerate(lebar, 1):
            ws.column_dimensions[get_column_letter(ci)].width = w
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def buat(s, klien: Klien, format_: str = "xlsx", hari: int = 30) -> tuple[str, str, bytes]:
    """Kembalikan (nama_berkas, jenis_konten, data)."""
    hari = max(1, min(int(hari), 3650))
    baris = baris_klien(s, klien.id, hari)
    stempel = wib(now_utc()).strftime("%Y%m%d")
    ekstensi = "csv" if format_ == "csv" else "xlsx"
    nama = f"sigap-{klien.kode}-{hari}hari-{stempel}.{ekstensi}"
    if format_ == "csv":
        return nama, "text/csv; charset=utf-8", ke_csv(baris)
    catatan = [
        ["Keterangan", "Nilai"],
        ["Klien", klien.nama],
        ["Periode", f"{hari} hari terakhir"],
        ["Dibuat", iso_wib(now_utc()) + " WIB"],
        ["Jumlah berita", len(baris)],
        ["Sumber label", "koreksi analis > AI > leksikon kata kunci"],
        ["Catatan", "OPD = penanggung jawab topik hasil pemetaan otomatis, bukan penilaian kinerja resmi."],
    ]
    data = _tulis_xlsx([
        ("Berita", [KOLOM] + baris, [11, 70, 20, 28, 28, 10, 8, 14, 8, 14, 50]),
        ("Rekap OPD", [["OPD", "Berita", "Negatif", "Positif", "% negatif"]] + rekap_opd(baris), [40, 10, 10, 10, 11]),
        ("Catatan", catatan, [18, 80]),
    ])
    return nama, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", data
