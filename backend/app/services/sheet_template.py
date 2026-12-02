"""Generator templat XLSM/XLSX untuk pengumpul sosmed eksternal (kontrak lembar pengumpul).

Menghasilkan berkas Excel berformat baku (tab PETUNJUK, daftar_akun, posting, profil,
komentar) yang diisi pengumpul eksternal lalu dibaca `sheet_import.impor`.
"""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.services.sheet_import import KOLOM

NILAI_SAH = (
    ("platform", "instagram | facebook | tiktok | threads"),
    ("jenis_akun", "resmi_opd | pemkab | media | tokoh | warga | lainnya"),
    ("jenis_konten", "foto | video | reel | carousel | teks | live | story"),
    ("status", "ok | privat | tidak_ditemukan | diblokir | gagal"),
    ("terverifikasi / dibalas_akun / aktif", "ya | tidak"),
    ("sumber", "akun · tagar:#nama_tagar · kata:kata kunci"),
)

PETUNJUK = [
    ("Baris pertama", "Judul kolom — JANGAN diubah, dipindah, atau dihapus. Tambah data mulai baris 2."),
    ("Satu baris", "Satu posting / satu profil / satu komentar. Jangan menggabungkan sel (merge)."),
    ("Tambah saja", "Selalu TAMBAHKAN baris baru di bawah. Data lama jangan dihapus — SIGAP membuang duplikat sendiri."),
    ("Waktu", "Format YYYY-MM-DD HH:MM dalam WIB, mis. 2026-10-22 07:45."),
    ("Angka", "Bilangan bulat polos: 1200 (bukan '1,2 rb' / '1.2K'). Kosongkan bila tidak terlihat."),
    ("Kosong", "Biarkan sel kosong bila data tidak ada. Jangan isi '-', 'N/A', atau '0'."),
    ("akun", "USERNAME dari alamat profil, tanpa @. BUKAN nama tampilan."),
    ("id_posting", "Kode unik dari alamat posting: Instagram /p/KODE/, TikTok /video/ANGKA, Facebook id posting."),
    ("teks", "SALIN PERSIS caption asli (copy-paste), lengkap emoji & tagar. JANGAN diringkas."),
    ("tagar", "Dipisah koma tanpa spasi: #pasuruan,#bupatipasuruan."),
    ("komentar", "Maks. 30 komentar terbaru per posting < 3 hari. JANGAN catat nama pengomentar (data pribadi)."),
    ("Rentang", "Setiap kali jalan: ambil 48 jam terakhir semua akun di daftar_akun."),
]

KEPALA_FONT = Font(bold=True, color="FFFFFF")
KEPALA_ISI = PatternFill("solid", fgColor="1F6F4A")


def _tulis_tab(wb: Workbook, nama: str, judul: list[str], baris: list[list], lebar: list[int]) -> None:
    ws = wb.create_sheet(nama)
    for ci, j in enumerate(judul, 1):
        sel = ws.cell(row=1, column=ci, value=j)
        sel.font = KEPALA_FONT
        sel.fill = KEPALA_ISI
        sel.alignment = Alignment(wrap_text=True, vertical="center")
    for ri, b in enumerate(baris, 2):
        for ci, v in enumerate(b, 1):
            ws.cell(row=ri, column=ci, value=v)
    for ci, w in enumerate(lebar, 1):
        ws.column_dimensions[get_column_letter(ci)].width = w
    ws.freeze_panes = "A2"


def templat(daftar_akun: list[list[str]]) -> bytes:
    """Bangun berkas templat. `daftar_akun` = baris [platform, akun, url, opd, jenis_akun, aktif, catatan]."""
    wb = Workbook()
    wb.remove(wb.active)

    ws = wb.create_sheet("PETUNJUK")
    ws.cell(row=1, column=1, value="Aturan").font = KEPALA_FONT
    ws.cell(row=1, column=1).fill = KEPALA_ISI
    ws.cell(row=1, column=2, value="Penjelasan").font = KEPALA_FONT
    ws.cell(row=1, column=2).fill = KEPALA_ISI
    for ri, (aturan, jelas) in enumerate(PETUNJUK, 2):
        ws.cell(row=ri, column=1, value=aturan)
        ws.cell(row=ri, column=2, value=jelas)
    ws.cell(row=len(PETUNJUK) + 3, column=1, value="Daftar nilai sah").font = Font(bold=True)
    for ri, (k, v) in enumerate(NILAI_SAH, len(PETUNJUK) + 4):
        ws.cell(row=ri, column=1, value=k)
        ws.cell(row=ri, column=2, value=v)
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 110

    _tulis_tab(wb, "daftar_akun", KOLOM["daftar_akun"], daftar_akun, [11, 30, 46, 44, 12, 7, 30])
    _tulis_tab(wb, "posting", KOLOM["posting"], [], [17, 10, 22, 18, 40, 17, 12, 60, 24, 8, 9, 8, 8, 9, 36, 16, 20])
    _tulis_tab(wb, "profil", KOLOM["profil"], [], [17, 10, 22, 30, 10, 10, 13, 12, 14, 30])
    _tulis_tab(wb, "komentar", KOLOM["komentar"], [], [17, 10, 18, 22, 17, 70, 7, 12])

    import io

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
