#!/usr/bin/env bash
# Pasang SIGAP v2 di VPS yang SUDAH menjalankan prototipe.
# Aman: tidak menyentuh /etc/nginx/nginx.conf, hanya menyisipkan blok /baru/ ke vhost sigap.
set -euo pipefail

APP=/opt/sigap
VHOST=/etc/nginx/sites-enabled/sigap-sigap.wonten.tech
SNIP=$APP/deploy/nginx-baru.conf
MARK_A='# >>> sigap-v2 /baru/'
MARK_B='# <<< sigap-v2 /baru/'

log() { printf '\033[1;32m[%s]\033[0m %s\n' "$(date +%H:%M:%S)" "$*"; }

log "1/8 kepemilikan & direktori"
mkdir -p "$APP/web" "$APP/data" "$APP/backups"
chown -R rzky:rzky "$APP" 2>/dev/null || true

log "2/8 lengkapi .env (idempoten)"
cd "$APP"
grep -q '^DB_PASS=' .env || echo "DB_PASS=$(grep -oP 'sigap:\K[^@]+' <<< "$(grep '^SIGAP_DATABASE_URL' .env)")" >> .env
grep -q '^SIGAP_COOKIE_NAME=' .env || echo 'SIGAP_COOKIE_NAME=sigap2_sesi' >> .env
grep -q '^SIGAP_HOSTS=' .env || echo 'SIGAP_HOSTS=sigap.wonten.tech' >> .env
grep -q '^SIGAP_LISENSI_KLIEN=' .env || echo 'SIGAP_LISENSI_KLIEN="Pemerintah Kabupaten Pasuruan"' >> .env
# pastikan kunci AI kosong di produksi (diisi lewat panel)
sed -i 's|^SIGAP_LLM_API_KEY=.*|SIGAP_LLM_API_KEY=|' .env
chmod 600 .env

log "3/8 build & jalankan container"
docker compose -f docker-compose.prod.yml up -d --build
for i in $(seq 1 40); do
  if curl -fsS http://127.0.0.1:8080/health >/dev/null 2>&1; then break; fi
  sleep 3
done
curl -fsS http://127.0.0.1:8080/health || { docker compose -f docker-compose.prod.yml logs --tail 40 api; exit 1; }
echo

log "4/8 migrasi skema (alembic)"
docker compose -f docker-compose.prod.yml exec -T api .venv/bin/python -m alembic upgrade head

log "5/8 seed data dasar (idempoten)"
docker compose -f docker-compose.prod.yml exec -T api .venv/bin/python - <<'PY'
from app.db import get_db, session
from app.models import Base
from app.seed.seed import jalankan
Base.metadata.create_all(get_db().engine)   # jaring aman; tidak menghapus apa pun
s = session()
try:
    jalankan(s)
finally:
    s.close()
print("seed selesai")
PY

log "6/8 akun admin"
docker compose -f docker-compose.prod.yml exec -T api .venv/bin/python - <<'PY'
import secrets
from app.core.security import hash_sandi
from app.db import now_utc, session
from app.models import Klien, Pengguna

s = session()
try:
    k = s.query(Klien).first()
    u = s.query(Pengguna).filter_by(nama_pengguna="admin").first()
    if u is None:
        sandi = "SIGAP-" + secrets.token_urlsafe(9)
        s.add(Pengguna(klien_id=k.id, nama_pengguna="admin", nama_tampil="Admin Diskominfo",
                       peran="admin", sandi_hash=hash_sandi(sandi), aktif=True, dibuat=now_utc()))
        s.commit()
        print("SANDI_ADMIN=" + sandi)
    else:
        print("akun admin sudah ada (sandi tidak diubah)")
finally:
    s.close()
PY

log "7/8 sisipkan /baru/ ke vhost nginx"
if ! grep -q "$MARK_A" "$VHOST"; then
  cp "$VHOST" "$VHOST.bak-sigap2-$(date +%s)"
  python3 - "$VHOST" "$SNIP" "$MARK_A" "$MARK_B" <<'PY'
import sys
vhost, snip, a, b = sys.argv[1:5]
teks = open(vhost, encoding='utf-8').read()
blok = open(snip, encoding='utf-8').read().strip()
sisip = f"\n    {a}\n{chr(10).join('    ' + l if l.strip() else l for l in blok.splitlines())}\n    {b}\n"
penanda = "    location / {"
i = teks.find(penanda)
if i < 0:
    raise SystemExit("blok 'location / {' tidak ditemukan")
open(vhost, 'w', encoding='utf-8').write(teks[:i] + sisip + "\n" + teks[i:])
print("disisipkan sebelum location /")
PY
fi
nginx -t && systemctl reload nginx

log "8/8 salin data prototipe"
cp -f "$APP/deploy/migrate_proto.py" "$APP/data/migrate_proto.py"
docker compose -f docker-compose.prod.yml exec -T api python /data/migrate_proto.py || true

log "verifikasi"
curl -s -o /dev/null -w "  /baru/          -> %{http_code}\n" https://sigap.wonten.tech/baru/
curl -s -o /dev/null -w "  /baru/api/health -> %{http_code}\n" https://sigap.wonten.tech/baru/api/v1/healthz
curl -s https://sigap.wonten.tech/baru/api/v1/lisensi | head -c 160; echo
echo "SELESAI"
