# Cloudflare Worker — Perisai Pemeliharaan SIGAP Pasuruan

Worker ini berjalan di jaringan edge Cloudflare (di luar VPS) agar saat VPS / datacenter (mis. Awan Data) mengalami gangguan atau maintenance, pengguna **tidak melihat layar error browser (`ERR_CONNECTION_TIMED_OUT`)**, melainkan halaman Pemeliharaan Resmi SIGAP Pasuruan (`503 Service Unavailable`) yang otomatis memeriksa pemulihan setiap 30 detik.

## Cara Mengaktifkan untuk `sigap.wonten.tech`

1. **Tambahkan domain `wonten.tech` ke Cloudflare** (paket Free).
2. **Salin seluruh DNS record yang ada di Hostinger** (`wonten.tech`, `sigap`, `app`, `puskesmas`, `kantor`, `pas`, `admin`, `video`, `youtube`, MX/TXT email bila ada) ke Cloudflare terlebih dahulu agar layanan lain tidak terputus.
3. **Ganti 2 Nameserver** di panel Hostinger ke Nameserver yang diberikan Cloudflare, lalu tunggu status menjadi **Active**.
4. Di Cloudflare → **DNS**, aktifkan proxy awan oranye (**Proxied**) untuk `sigap.wonten.tech` (arah ke `103.178.175.15`), dan set **SSL/TLS → Full (strict)**.
5. Aktifkan blok `"routes"` di `wrangler.jsonc` lalu deploy:
   ```bash
   npm install
   npm run cf-typegen
   npm run typecheck
   npm run deploy
   ```

## Mode Pemeliharaan Manual (1 Klik)
Di Cloudflare Dashboard → **Workers & Pages → sigap-maintenance → Settings → Variables and Secrets**, ubah `MAINTENANCE_MODE` menjadi `"true"` untuk menutup akses sementara saat pemeliharaan terencana, lalu kembalikan ke `"false"` setelah selesai.
