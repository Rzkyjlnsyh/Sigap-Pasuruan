# SIGAPP — Ruang Kendali Isu Publik (Refactoring v2)

Refactoring modern dari [`BankJeck45/sigap-pasuruan`](https://github.com/BankJeck45/sigap-pasuruan)
(prototipe Python-stdlib + SQLite + vanilla JS) ke stack yang aman, scalable, dan maintainable.

> **Analisis kritis lengkap** (22 fitur yang dipertahankan, bug B1–B10, temuan keamanan S1–S15,
> utang arsitektur A1–A8, justifikasi stack berdasar riset CVE Okt 2026): lihat
> **[ANALISIS-REFRACTORING.md](ANALISIS-REFRACTORING.md)**.

## Stack
| Lapisan | Teknologi |
|---|---|
| Backend | Python 3.11+ · FastAPI · Pydantic v2 · SQLAlchemy 2.0 · Alembic |
| Database | PostgreSQL 17 (produksi) · SQLite (dev) |
| Keamanan | Sesi server-side (HttpOnly/SameSite=Strict/Secure) · PBKDF2 600k · CSRF ganda (header+Origin) · rate-limit berlapis · guard SSRF · validasi Host header · audit append-only |
| Frontend | React 18 + TypeScript + Vite + TailwindCSS · Recharts (SVG) · font & peta lokal (tanpa CDN) |
| Laporan | WeasyPrint (PDF, url_fetcher dibatalkan) · openpyxl (XLSX) |
| Scheduler | APScheduler (jadwal dari tabel pengaturan — bisa diubah admin tanpa restart) |
| Deploy | Docker Compose (app + db + nginx) |

## Struktur
```
sigap-app/
├── ANALISIS-REFRACTORING.md     ← hasil bedah repo lama & keputusan refactoring
├── .env.example                 ← templat rahasia (salin → .env)
├── data/                        ← wilayah.json, opd_pasuruan.json, pasuruan-peta.json, logo, font
├── backend/
│   ├── app/
│   │   ├── main.py              ← FastAPI + middleware keamanan + SPA
│   │   ├── config.py, db.py     ← settings bertipe & koneksi (SQLite dev / PG prod)
│   │   ├── models/__init__.py   ← 26 tabel (SQLAlchemy 2.0 Mapped)
│   │   ├── core/                ← security.py, deps.py (RBAC), audit.py, rate_limit.py
│   │   ├── api/                 ← auth, dashboard, kelola, ops, admin (5 router, validasi ketat)
│   │   ├── services/            ← classifier, llm, pipeline/(crawler, cleaner, runner),
│   │   │                          agents, analytics, social_monitor, youtube, sheet_import,
│   │   │                          reports, morning_brief, exporter, backup, notifier, settings
│   │   ├── scheduler.py         ← jadwal dari DB (WIB)
│   │   ├── seed/seed.py         ← taksonomi 21 kategori, 8 sumber, 62 OPD, akun resmi
│   │   └── cli.py               ← init-db, buat-pengguna, pipeline, laporan, dll.
│   └── tests/                   ← pytest (unit + integrasi API)
├── frontend/                    ← React SPA (14 halaman), build → diserve backend
└── deploy/                      ← Dockerfile, docker-compose.yml, nginx.conf, PANDUAN-DEPLOY.md
```

## Menjalankan (dev)
```bash
# backend (terminal 1)
cd backend
pip install -e ".[dev]"
SIGAP_ENVIRONMENT=development SIGAP_COOKIE_SECURE=false SIGAP_SCHEDULER_ENABLED=false \
  uvicorn app.main:app --port 8000

# frontend (terminal 2)
cd frontend && npm ci && npm run dev        # http://localhost:5173 (proxy /api → 8000)
```

Buat akun:
```bash
python -m app.cli init-db
python -m app.cli buat-pengguna admin --peran admin --tampil "Admin Diskominfo"
```

## Menjalankan (produksi)
Lihat [deploy/PANDUAN-DEPLOY.md](deploy/PANDUAN-DEPLOY.md) (Docker Compose + nginx + TLS + cadangan).

## Uji
```bash
cd backend && .venv/Scripts/python -m pytest tests/ -v   # 97 tes (unit + integrasi + MFA + audit-chain + dialek PG + mesin + koran-foto + lisensi + pantau website OPD + penyedia AI terenkripsi + jadwal)
cd frontend && npm run typecheck && npm run build
```

## Fitur (semua 22 modul repo lama terbawa)
Ruang Kendali · Pantauan Berita (filter, koreksi label) · Isu & Tindak Lanjut (state machine +
riwayat) · Peringatan (4 agen + kirim email/Telegram/WA) · Peta Persebaran (choropleth SVG 24
kecamatan, antrean T4) · Pantauan Sosmed (lembar pengumpul + YouTube, anonymize warga) · Rating
Sosmed OPD (skor jujur per platform) · Kinerja OPD · Laporan PDF harian/mingguan/bulanan + Kabar
Pagi (koran Telegram 05.00 WIB) · Ekspor XLSX/CSV (anti injeksi rumus) · Kata Kunci & Akun (kuota)
· Sumber (CRUD + uji) · Taksonomi & Pengaturan (dari panel) · Audit append-only · Pengguna & RBAC
(5 peran) · **MFA TOTP** (QR + kode pemulihan, opt-in per pengguna) · Audit **hash-chaining
tamper-evident** · Cadangan teruji-pulih · Akurasi label · Multi-tenant (klien + kuota) ·
API mesin ber-kunci `sgp_...` untuk klien eksternal · Templat lembar pengumpul sosmed (XLSX) ·
Pengaturan ber-**5 tab** (Penyedia AI · Notifikasi · Akun & Keamanan · Katalog & Sistem · Jejak Audit) dengan pencarian parameter · Panel **Penyedia AI** (URL/model/kunci diatur dari UI, kunci terenkripsi; bawaan DeepSeek) · **Jadwal & sumber crawler** bisa diubah tanpa restart · Pantau **57 website resmi OPD 2026** (status + terbitan masuk alur berita) · **LLM netral provider** (`SIGAP_LLM_*`, bawaan DeepSeek) · Penemuan akun otomatis dari situs OPD · Pengaya media koran (og:image/description) · **Animasi paritas prototipe** (cangkang mengambang, pil menu meluncur, tetesan ganti tema, latar login beranimasi) · **Chip lisensi
klien di topbar** (`SIGAP_LISENSI_*`: klien, mulai, sampai, hari tersisa).

**Uji**: 97 pytest · ruff bersih · tsc 0 galat · build Vite · **25/25 uji GUI Playwright**
(`frontend/e2e/sigap-ui.mjs`, tangkapan layar di `shots-ui/`) · audit dependensi 0 kerentanan
(pip-audit + npm audit; CI: `.github/workflows/ci.yml`).

## Perbedaan perilaku yang disengaja (didokumentasikan)
1. `data-embed.js` dihapus — dasbor mengambil data via API JSON terpaginasi (perbaikan B9).
2. Model dua-server (mesin/dasbor) disederhanakan jadi satu deployment multi-tenant; topologi
   terpisah tetap bisa lewat nginx bila diperlukan.
3. PDF memakai WeasyPrint (bukan Chrome headless) — di Windows dev PDF dilewati dengan pesan jujur,
   HTML tetap dibuat; di Docker/Linux PDF penuh.
4. Sesi panel admin kini tersimpan di DB (bukan memori proses) — restart tidak memaksa login ulang.
