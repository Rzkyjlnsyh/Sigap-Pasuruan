#!/usr/bin/env bash
# Uji asap API SIGAP v2. Pemakaian: smoke.sh <base_url> <host_header> <sandi_admin>
BASE=${1:-http://127.0.0.1:8080}; HOST=${2:-sigap.wonten.tech}; SANDI=${3:-}
J=$(mktemp)
echo -n "healthz: "; curl -s -H "Host: $HOST" "$BASE/api/v1/healthz"; echo
echo -n "login: "
curl -s -c "$J" -H "Host: $HOST" -H 'Content-Type: application/json' -H 'X-Sigap-CSRF: 1' \
  -d "{\"username\":\"admin\",\"password\":\"$SANDI\"}" "$BASE/api/v1/auth/masuk" | cut -c1-160; echo
for u in auth/saya lisensi ringkasan isu peringatan laporan admin/ai admin/pengaturan admin/audit admin/kesehatan admin/situs-opd; do
  printf '%-28s ' "$u"; curl -s -o /dev/null -w '%{http_code}\n' -b "$J" -H "Host: $HOST" "$BASE/api/v1/$u"
done
rm -f "$J"
