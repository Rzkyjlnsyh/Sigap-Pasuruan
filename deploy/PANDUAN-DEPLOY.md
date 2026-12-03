# PANDUAN DEPLOY SIGAP (refactoring)

## Arsitektur produksi
```
Browser ── HTTPS ── nginx (docker) ── FastAPI/uvicorn (docker) ── PostgreSQL 17 (docker)
                                    └── APScheduler (job terjadwal, WIB)
Volume: db-data (database), app-data (laporan PDF, koran, cadangan)
```

## 1. Siapkan server
Ubuntu 22.04/24.04 + Docker Engine + Compose plugin. Domain A record mengarah ke server.

```bash
git clone <repo-refactoring> sigap-app && cd sigap-app
cp .env.example .env
```

## 2. Isi .env (wajib)
```bash
openssl rand -hex 32   # → SIGAP_SECRET_KEY
SIGAP_SECRET_KEY=<hasil-di-atas>
SIGAP_HOSTS=sigap.pasuruankab.go.id
SIGAP_LLM_API_URL=https://api.deepseek.com/chat/completions   # OpenAI-compatible
SIGAP_LLM_API_KEY=...            # kosong = label AI mati (leksikon tetap jalan)
SIGAP_LLM_MODEL=deepseek-chat
SIGAP_BATAS_LOGIN=10            # percobaan login / 15 menit / IP
SIGAP_BATAS_API=240            # permintaan API / menit / IP
SIGAP_YOUTUBE_API_KEY=...       # opsional
SIGAP_TELEGRAM_TOKEN=...        # opsional
SIGAP_LISENSI_KLIEN="Pemerintah Kabupaten Pasuruan"   # opsional (chip lisensi topbar)
SIGAP_LISENSI_MULAI=2026-02-01
SIGAP_LISENSI_SAMPAI=2027-02-28
SIGAP_DB_PASSWORD=$(openssl rand -hex 16)
```

## 3. Bangun frontend (sekali, di mesin build)
```bash
cd frontend && npm ci && npm run build && cd ..
```

## 4. Sertifikat TLS (sebelum nginx up)
```bash
docker run --rm -p 80:80 -v sigap_certbot-etc:/etc/letsencrypt \
  -v sigap_certbot-www:/var/www/certbot certbot/certbot certonly --standalone \
  -d sigap.pasuruankab.go.id --agree-tos -m admin@pasuruankab.go.id
```
(nginx.conf memakai symlink `live/sigap/`; sesuaikan `-d` & nama, atau gunakan certbot webroot setelah nginx jalan.)

## 5. Jalankan
```bash
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml exec app python -m app.cli init-db
# buat admin dasbor:
docker compose -f deploy/docker-compose.yml exec app python -m app.cli buat-pengguna admin --peran admin --tampil "Admin Diskominfo"
```

## 6. Perawatan
```bash
# cadangan manual (selain otomatis 02:15 WIB):
docker compose -f deploy/docker-compose.yml exec app python -m app.cli cadangan
# log:
docker compose -f deploy/docker-compose.yml logs -f app
# uji kesehatan:
curl -fsS https://<domain>/api/v1/healthz
```

## Pembaruan aplikasi
```bash
git pull && cd frontend && npm ci && npm run build && cd ..
docker compose -f deploy/docker-compose.yml up -d --build
```

## Catatan keamanan produksi
- Semua rahasia hanya di `.env` (chmod 600). Jangan pernah commit.
- `SIGAP_COOKIE_SECURE=true` dan `SIGAP_HOSTS=<domain>` wajib di produksi (validasi host header).
- Batas laju ganda: nginx `limit_req` + middleware app.
- Audit append-only; cadangan harian otomatis teruji-pulih; retensi dikonfigurasi dari panel.
- Perbarui dependensi berkala (`pip-audit`, `npm audit`) — OWASP A03:2025 supply chain.

## Penyedia AI & jadwal crawler (tanpa deploy ulang)

- Admin membuka **Pengaturan → Penyedia AI**, mengisi alamat API (OpenAI-compatible),
  model, dan kunci. Kunci disimpan **terenkripsi** (HMAC-SHA256 keystream + tag) dan
  tidak pernah dikirim balik ke peramban; UI hanya menampilkan `••••<4 karakter terakhir>`.
- Tombol **Uji** memanggil provider dengan prompt kecil (maks 8 token) sebelum disimpan.
- Perubahan `jadwal_*` di **Pengaturan** langsung memuat ulang APScheduler
  (`scheduler.jadwal_ulang()`), tidak perlu restart layanan.
- Sumber berita (RSS/HTML) dan akun sosmed dikelola dari **Sumber & Kanal** dan
  **Kata Kunci & Akun**; website OPD dibaca bergilir maksimum 15 situs per siklus
  (`situs_maks_per_siklus`).
