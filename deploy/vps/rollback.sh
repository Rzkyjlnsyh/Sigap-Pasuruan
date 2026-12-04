#!/usr/bin/env bash
# Kembalikan sigap.wonten.tech ke prototipe lama (vhost hasil backup tahap 2).
set -euo pipefail
VHOST=/etc/nginx/sites-enabled/sigap-sigap.wonten.tech
BAK=/opt/sigap/backups/vhost-prototipe.conf
[ -f "$BAK" ] || { echo "backup tidak ada"; exit 1; }
cp "$BAK" "$VHOST"
nginx -t && systemctl reload nginx
systemctl start sigap-pipa.timer sigap-sosmed.timer sigap-lembar.timer sigap-koran.timer 2>/dev/null || true
echo "ROLLBACK_SELESAI: prototipe kembali melayani"
