#!/usr/bin/env bash
# Tahap 1 — siapkan SIGAP v2 (container + DB + data) TANPA mengubah nginx / situs yang sedang tayang.
# Jalankan sebagai: sudo bash deploy/vps/tahap1-siapkan.sh
set -euo pipefail
APP=/opt/sigap
PROTO_DB=/opt/sigap-pasuruan/data/sigap.db
cd "$APP"

# web: pakai build base "/" bila sudah diunggah ke web.new
if [ -d web.new ]; then rm -rf web.old; [ -d web ] && mv web web.old; mv web.new web; fi

# .env idempoten
grep -q '^DB_PASS=' .env || echo "DB_PASS=$(grep '^SIGAP_DATABASE_URL' .env | sed -E 's#.*sigap:([^@]+)@.*#\1#')" >> .env
sed -i 's/^SIGAP_HOSTS=.*/SIGAP_HOSTS=sigap.wonten.tech,127.0.0.1,localhost/' .env
sed -i 's|^SIGAP_LLM_API_KEY=.*|SIGAP_LLM_API_KEY=|' .env
grep -q '^SIGAP_COOKIE_NAME=' .env || echo 'SIGAP_COOKIE_NAME=sigap_sesi' >> .env
chmod 600 .env

docker compose -f docker-compose.prod.yml up -d --build
for i in $(seq 1 40); do curl -fsS http://127.0.0.1:8080/api/v1/healthz >/dev/null 2>&1 && break; sleep 3; done
curl -fsS http://127.0.0.1:8080/api/v1/healthz || { docker compose -f docker-compose.prod.yml logs --tail 60 api; exit 1; }
echo

# Aplikasi membuat skema dari model saat start; bila alembic belum tercatat, tandai 'head' (skema sama), selain itu upgrade biasa.
if docker compose -f docker-compose.prod.yml exec -T api python -m alembic current 2>/dev/null | grep -q '(head)'; then
  echo 'alembic sudah di head'
elif ! docker compose -f docker-compose.prod.yml exec -T api python -m alembic upgrade head; then
  echo 'upgrade gagal (skema sudah ada) -> stamp head'
  docker compose -f docker-compose.prod.yml exec -T api python -m alembic stamp head
fi

docker compose -f docker-compose.prod.yml exec -T api python - <<'PY'
from app.db import get_db, session
from app.models import Base
from app.seed.seed import jalankan
Base.metadata.create_all(get_db().engine)
s = session()
try:
    jalankan(s)
finally:
    s.close()
print("seed selesai")
PY

# salinan konsisten DB prototipe (backup API SQLite, aman saat DB sedang dipakai)
python3 - "$PROTO_DB" "$APP/data/sigap.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
dst = sqlite3.connect(sys.argv[2])
src.backup(dst); dst.close(); src.close()
print("salinan DB prototipe OK")
PY
chown rzky:rzky "$APP/data/sigap.db"
cp -f deploy/migrate_proto.py data/migrate_proto.py
docker compose -f docker-compose.prod.yml exec -T api python /data/migrate_proto.py

docker compose -f docker-compose.prod.yml exec -T api python - <<'PY'
import secrets
from app.core.security import hash_sandi
from app.db import now_utc, session
from app.models import Klien, Pengguna
s = session()
try:
    k = s.query(Klien).first()
    if s.query(Pengguna).filter_by(nama_pengguna="admin").first() is None:
        sandi = "SIGAP-" + secrets.token_urlsafe(9)
        s.add(Pengguna(klien_id=k.id, nama_pengguna="admin", nama_tampil="Admin Diskominfo",
                       peran="admin", sandi_hash=hash_sandi(sandi), aktif=True, dibuat=now_utc()))
        s.commit()
        print("SANDI_ADMIN=" + sandi)
    else:
        print("akun admin sudah ada")
finally:
    s.close()
PY
echo TAHAP1_SELESAI
