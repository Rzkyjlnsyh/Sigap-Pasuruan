#!/bin/bash
# SIGAP Production Deployment Script
# Run on VPS as root: bash deploy.sh

set -euo pipefail

# =====================================================================
# KONFIGURASI
# =====================================================================
DOMAIN="sigap2.wonten.tech"
APP_DIR="/opt/sigap"
REPO_URL="https://github.com/Rzkyjlnsyh/Sigap-Pasuruan.git"
APP_USER="sigap"
DB_NAME="sigap"
DB_USER="sigap"

# =====================================================================
# FUNGSI BANTU
# =====================================================================
log() { echo -e "\033[1;32m[$(date '+%H:%M:%S')]\033[0m $*"; }
err() { echo -e "\033[1;31m[ERROR]\033[0m $*" >&2; }
warn() { echo -e "\033[1;33m[WARN]\033[0m $*"; }

check_root() {
    if [[ $EUID -ne 0 ]]; then
        err "Jalankan sebagai root: sudo bash $0"
        exit 1
    fi
}

# =====================================================================
# 1. PERSIAPAN SISTEM
# =====================================================================
setup_system() {
    log "Update sistem & install dependensi..."
    apt-get update && apt-get install -y \
        curl wget git nginx certbot python3-certbot-nginx \
        postgresql postgresql-contrib \
        docker.io docker-compose-plugin \
        ufw fail2ban \
        htop iotop

    # Enable services
    systemctl enable --now postgresql nginx docker
}

# =====================================================================
# 2. USER & DIREKTORI
# =====================================================================
setup_user() {
    log "Buat user & direktori..."
    id -u "$APP_USER" &>/dev/null || useradd -m -s /bin/bash -G docker "$APP_USER"

    mkdir -p /opt/sigap/{data,logs,backups,ssl}
    chown -R "$APP_USER:$APP_USER" /opt/sigap
    chmod 750 /opt/sigap
    chmod 700 /opt/sigap/ssl
}

# =====================================================================
# 3. DATABASE POSTGRESQL
# =====================================================================
setup_database() {
    log "Setup PostgreSQL..."
    sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'" | grep -q 1 || \
        sudo -u postgres psql -c "CREATE USER $DB_USER WITH PASSWORD '$DB_PASS';"

    sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1 || \
        sudo -u postgres psql -c "CREATE DATABASE $DB_NAME OWNER $DB_USER;"

    # Grant privileges
    sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE $DB_NAME TO $DB_USER;"
}

# =====================================================================
# 4. DEPLOY APLIKASI
# =====================================================================
deploy_app() {
    log "Clone & build aplikasi..."
    cd /opt/sigap

    if [[ -d .git ]]; then
        sudo -u "$APP_USER" git fetch origin
        sudo -u "$APP_USER" git reset --hard origin/main
    else
        sudo -u "$APP_USER" git clone "$REPO_URL" .
    fi

    # Buat .env dari template
    if [[ ! -f .env ]]; then
        cp .env.production.example .env
        warn "EDIT .env DENGAN NILAI PRODUKSI SEBELUM LANJUT!"
        echo "  nano .env"
        read -p "Tekan Enter setelah selesai edit .env..."
    fi

    # Build & start containers
    log "Build & start Docker containers..."
    docker compose -f docker-compose.prod.yml build --no-cache
    docker compose -f docker-compose.prod.yml up -d

    # Tunggu database siap
    log "Tunggu database siap..."
    sleep 10

    # Jalankan migrasi database
    log "Jalankan migrasi database..."
    docker compose -f docker-compose.prod.yml exec -T backend \
        .venv/bin/python -m alembic upgrade head
}

# =====================================================================
# 5. NGINX & SSL
# =====================================================================
setup_nginx() {
    log "Konfigurasi Nginx..."
    cp deploy/nginx.prod.conf /etc/nginx/nginx.conf
    nginx -t && systemctl reload nginx

    # SSL dengan Let's Encrypt
    log "Dapatkan sertifikat SSL Let's Encrypt..."
    certbot --nginx -d sigap2.wonten.tech -d sigap.wonten.tech \
        --non-interactive --agree-tos -m admin@wonten.tech --redirect

    # Auto-renewal
    systemctl enable --now certbot.timer
}

# =====================================================================
# 6. FIREWALL & HARDENING
# =====================================================================
setup_firewall() {
    log "Konfigurasi firewall..."
    ufw --force enable
    ufw default deny incoming
    ufw default allow outgoing
    ufw allow ssh
    ufw allow 80/tcp
    ufw allow 443/tcp
    ufw allow from 127.0.0.1 to any port 8096,8097,8098 proto tcp

    # Fail2ban
    cat > /etc/fail2ban/jail.d/sigap.conf <<'EOF'
[nginx-http-auth]
enabled = true
maxretry = 3

[nginx-limit-req]
enabled = true
maxretry = 10
EOF
    systemctl enable --now fail2ban
}

# =====================================================================
# 7. SYSTEMD SERVICES (untuk auto-start container)
# =====================================================================
setup_systemd() {
    log "Buat systemd service untuk auto-start..."
    cat > /etc/systemd/system/sigap-docker.service <<'EOF'
[Unit]
Description=SIGAP Docker Compose
Requires=docker.service
After=docker.service network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
WorkingDirectory=/opt/sigap
ExecStart=/usr/bin/docker compose -f docker-compose.prod.yml up -d
ExecStop=/usr/bin/docker compose -f docker-compose.prod.yml down
TimeoutStartSec=120

[Install]
WantedBy=multi-user.target
EOF

    systemctl daemon-reload
    systemctl enable --now sigap-docker.service
}

# =====================================================================
# 8. MIGRASI DATA DARI PROTOTIPE
# =====================================================================
migrate_data() {
    log "Migrasi data dari prototipe (SQLite) ke PostgreSQL..."

    cat > /opt/sigap/migrate.py <<'PYEOF'
#!/usr/bin/env python3
"""Migrasi data dari SQLite prototipe ke PostgreSQL produksi."""
import sqlite3
import psycopg2
from psycopg2.extras import RealDictCursor
import sys
import os

SQLITE_PATH = "/opt/sigap-pasuruan/data/sigap.db"
PG_DSN = os.environ.get("PG_DSN", "postgresql://sigap:sigap@localhost:5432/sigap")

TABLES = [
    "artikel", "opd", "akun_sosmed", "kategori", "sumber",
    "kata_kunci", "klien", "pengguna", "pengaturan",
    "situs_pantau", "opd_situs", "akun_sosmed", "sosmed_snapshot",
    "sosmed_posting", "konten_sosmed", "komentar_sosmed",
    "isu_tindak", "isu_riwayat", "peringatan", "laporan",
    "audit_logs", "cadangan", "ai_usage", "nlp_cache",
    "sync_runs", "mentions", "artikel_klien", "koreksi"
]

def migrate():
    if not os.path.exists(SQLITE_PATH):
        print(f"SQLite tidak ditemukan: {SQLITE_PATH}")
        return False

    sqlite = sqlite3.connect(SQLITE_PATH)
    sqlite.row_factory = sqlite3.Row
    pg = psycopg2.connect(PG_DSN)
    pg.autocommit = False

    try:
        for table in TABLES:
            cols = [c[1] for c in sqlite.execute(f"PRAGMA table_info({table})").fetchall()]
            if not cols:
                continue

            rows = sqlite.execute(f"SELECT {','.join(cols)} FROM {table}").fetchall()
            if not rows:
                continue

            placeholders = ','.join(['%s'] * len(cols))
            cols_str = ','.join(f'"{c}"' for c in cols)
            sql = f'INSERT INTO "{table}" ({cols_str}) VALUES ({placeholders}) ON CONFLICT DO NOTHING'

            with pg.cursor() as cur:
                cur.executemany(sql, rows)
                pg.commit()
                print(f"  {table}: {len(rows)} baris")

        print("Migrasi selesai.")
        return True
    except Exception as e:
        pg.rollback()
        print(f"Error migrasi: {e}")
        return False
    finally:
        sqlite.close()
        pg.close()

if __name__ == "__main__":
    migrate()
PYEOF

    chmod +x /opt/sigap/migrate.py
    sudo -u sigap PG_DSN="postgresql://sigap:${DB_PASS}@localhost:5432/sigap" python3 /opt/sigap/migrate.py
}

# =====================================================================
# MAIN
# =====================================================================
main() {
    check_root

    # Load environment
    if [[ -f /opt/sigap/.env ]]; then
        set -a; source /opt/sigap/.env; set +a
    else
        err "File .env tidak ditemukan. Copy dari .env.production.example dan isi."
        exit 1
    fi

    log "=== DEPLOY SIGAP PRODUKSI ==="
    setup_system
    setup_user
    setup_database
    deploy_app
    migrate_data
    setup_nginx
    setup_firewall
    setup_systemd

    log "=== DEPLOY SELESAI ==="
    log "Akses: https://sigap2.wonten.tech"
    log "Login default: admin / (lihat .env SIGAP_ADMIN_PASS)"
    log "PENTING: Ganti password default & isi SIGAP_LLM_API_KEY di Pengaturan → Penyedia AI"
}

main "$@"
