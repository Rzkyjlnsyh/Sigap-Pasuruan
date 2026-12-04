#!/usr/bin/env bash
# Tahap 2 — CUTOVER: ganti isi sigap.wonten.tech dari prototipe ke SIGAP v2.
# Aman: backup vhost lama, uji `nginx -t`, otomatis rollback bila gagal. Prototipe TIDAK dihapus.
# Rollback manual:  sudo bash deploy/vps/rollback.sh
set -euo pipefail
APP=/opt/sigap
VHOST=/etc/nginx/sites-enabled/sigap-sigap.wonten.tech
BAK=/opt/sigap/backups/vhost-prototipe.conf
PROTO_DB=/opt/sigap-pasuruan/data/sigap.db
cd "$APP"

echo "1/5 salin data terbaru dari prototipe (delta, aman diulang)"
python3 - "$PROTO_DB" "$APP/data/sigap.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
src.backup(dst); dst.close(); src.close()
PY
cp -f deploy/migrate_proto.py data/migrate_proto.py
docker compose -f docker-compose.prod.yml exec -T api python /data/migrate_proto.py | tail -3

echo "2/5 backup vhost lama"
mkdir -p "$(dirname "$BAK")"; [ -f "$BAK" ] || cp "$VHOST" "$BAK"

echo "3/5 pasang snippet & vhost baru"
mkdir -p /etc/nginx/snippets
cp deploy/sigap-proxy.conf /etc/nginx/snippets/sigap-proxy.conf
cp deploy/nginx-sigap.conf "$VHOST"

echo "4/5 uji & muat ulang nginx"
if nginx -t; then
  systemctl reload nginx
else
  echo "nginx -t GAGAL -> rollback"; cp "$BAK" "$VHOST"; nginx -t && systemctl reload nginx; exit 1
fi

echo "5/5 verifikasi"
for p in / /api/v1/healthz /masuk.html /data/sigap.db /.env; do
  printf '%-22s ' "$p"; curl -s -o /dev/null -w '%{http_code}\n' "https://sigap.wonten.tech$p"
done
echo CUTOVER_SELESAI
