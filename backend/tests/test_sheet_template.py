"""Tes templat lembar pengumpul: struktur tab + isi daftar_akun + dapat dibaca kembali oleh impor."""
from __future__ import annotations

import io

from openpyxl import load_workbook

from app.services.sheet_import import baca_xlsx
from app.services.sheet_template import KOLOM, templat


def test_templat_struktur_dan_roundtrip():
    daftar = [["instagram", "dinkes.kabpas", "https://instagram.com/dinkes.kabpas", "Dinas Kesehatan",
               "resmi_opd", "ya", "uji"]]
    data = templat(daftar)
    assert data[:2] == b"PK"  # xlsx valid

    wb = load_workbook(io.BytesIO(data))
    assert wb.sheetnames == ["PETUNJUK", "daftar_akun", "posting", "profil", "komentar"]

    # judul kolom tiap tab sesuai kontrak
    for tab in ("daftar_akun", "posting", "profil", "komentar"):
        judul = [c.value for c in wb[tab][1]]
        assert judul == KOLOM[tab], tab

    # daftar_akun terisi
    ws = wb["daftar_akun"]
    assert ws.cell(row=2, column=1).value == "instagram"
    assert ws.cell(row=2, column=2).value == "dinkes.kabpas"

    # baca ulang dengan pembaca impor (roundtrip) — tab posting kosong tapi format dipahami
    lembar = baca_xlsx(data)
    assert set(lembar) >= {"daftar_akun", "posting", "profil", "komentar"}
    assert lembar["daftar_akun"][0]["akun"] == "dinkes.kabpas"


def test_templat_tanpa_akun_tetap_valid():
    data = templat([])
    lembar = baca_xlsx(data)
    assert lembar["daftar_akun"] == []
    assert lembar["posting"] == []
