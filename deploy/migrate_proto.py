#!/usr/bin/env python3
"""Salin data penting dari basis data prototipe (SQLite) ke PostgreSQL SIGAP v2.

Dijalankan DI DALAM container API:  docker compose exec -T api python /data/migrate_proto.py
Aman diulang: seluruh penulisan memakai ON CONFLICT DO NOTHING.

Yang TIDAK disalin (sengaja): pengguna, klien, kategori, sumber, opd, akun_sosmed —
keenam tabel itu dibangun ulang oleh seed idempoten dengan data OPD 2026 terbaru.
"""
from __future__ import annotations

import os
import sqlite3
import sys
from datetime import date, datetime, timezone

import psycopg

SQLITE = os.environ.get("SIGAP_SQLITE_SUMBER", "/data/sigap.db")
PG = os.environ.get("SIGAP_DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://")

URUTAN = [
    "artikel",
    "mentions",
    "artikel_klien",
    "koreksi",
    "peringatan",
    "laporan",
    "ai_usage",
    "nlp_cache",
    "sync_runs",
    "isu_tindak",
    "isu_riwayat",
    # audit_logs & cadangan SENGAJA tidak disalin: rantai hash v2 harus mulai bersih,
    # dan catatan cadangan prototipe merujuk berkas yang tidak ada di sistem baru.
]

ID_TABEL = {"artikel", "mentions", "peringatan", "laporan", "ai_usage", "sync_runs",
            "isu_tindak", "isu_riwayat", "audit_logs", "cadangan"}


def _tgl(nilai: str):
    teks = nilai.strip()
    if not teks:
        return None
    teks = teks.replace("Z", "+00:00")
    for upaya in (teks, teks.replace(" ", "T", 1)):
        try:
            return datetime.fromisoformat(upaya)
        except ValueError:
            continue
    for pola in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            d = datetime.strptime(teks[:19], pola)
            return d
        except ValueError:
            continue
    return None


def _sesuaikan(nilai, tipe: str):
    if nilai is None:
        return None
    tipe = (tipe or "").lower()
    if tipe in ("timestamp without time zone", "timestamp with time zone"):
        return _tgl(nilai) if isinstance(nilai, str) else nilai
    if tipe == "date":
        d = _tgl(nilai) if isinstance(nilai, str) else nilai
        return d.date() if isinstance(d, datetime) else d
    if tipe == "boolean":
        if isinstance(nilai, str):
            return nilai.strip().lower() in ("1", "true", "ya", "t", "y")
        return bool(nilai)
    if tipe in ("integer", "bigint", "smallint"):
        try:
            return int(nilai)
        except (TypeError, ValueError):
            return None
    if tipe in ("double precision", "real", "numeric"):
        try:
            return float(nilai)
        except (TypeError, ValueError):
            return None
    if isinstance(nilai, bytes):
        return nilai.decode("utf-8", "replace")
    if isinstance(nilai, str):
        return nilai.replace("\x00", "")
    return nilai


def _potong(nilai, maks):
    """Pangkas teks yang melebihi panjang kolom tujuan (varchar(n))."""
    if maks and isinstance(nilai, str) and len(nilai) > maks:
        return nilai[: maks - 1] + "�"
    return nilai


def main() -> int:
    if not PG:
        print("SIGAP_DATABASE_URL kosong", file=sys.stderr)
        return 2
    if not os.path.exists(SQLITE):
        print(f"SQLite tidak ada: {SQLITE}", file=sys.stderr)
        return 2

    lite = sqlite3.connect(SQLITE)
    lite.row_factory = sqlite3.Row
    pg = psycopg.connect(PG)
    pg.autocommit = False
    cur = pg.cursor()

    cur.execute(
        """select table_name, column_name, data_type, character_maximum_length
             from information_schema.columns
            where table_schema = 'public'"""
    )
    target: dict[str, dict[str, str]] = {}
    batas: dict[tuple[str, str], int | None] = {}
    for tabel, kolom, tipe, maks in cur.fetchall():
        target.setdefault(tabel, {})[kolom] = tipe
        batas[(tabel, kolom)] = maks

    total = 0
    for tabel in URUTAN:
        if tabel not in target:
            print(f"  {tabel}: dilewati (tidak ada di skema v2)")
            continue
        sumber = [r[1] for r in lite.execute(f"PRAGMA table_info({tabel})").fetchall()]
        if not sumber:
            print(f"  {tabel}: dilewati (tidak ada di SQLite)")
            continue
        kolom = [k for k in sumber if k in target[tabel]]
        if not kolom:
            print(f"  {tabel}: dilewati (tidak ada kolom yang sama)")
            continue

        baris = lite.execute(f"SELECT {','.join(kolom)} FROM {tabel}").fetchall()
        if not baris:
            print(f"  {tabel}: 0 baris")
            continue

        nilai = [
            tuple(_potong(_sesuaikan(r[k], target[tabel][k]), batas[(tabel, k)]) for k in kolom)
            for r in baris
        ]
        daftar_kolom = ",".join(f'"{k}"' for k in kolom)
        marcador = ",".join(["%s"] * len(kolom))
        sql = (
            f'INSERT INTO "{tabel}" ({daftar_kolom}) VALUES ({marcador}) '
            "ON CONFLICT DO NOTHING"
        )
        try:
            cur.executemany(sql, nilai)
            pg.commit()
            print(f"  {tabel}: {len(nilai)} baris disalin")
            total += len(nilai)
        except Exception as e:  # satu tabel gagal tidak membatalkan sisanya
            pg.rollback()
            print(f"  {tabel}: GAGAL — {str(e)[:160]}")

    # selaraskan sequence agar INSERT baru tidak bentrok dengan id hasil salinan
    for tabel in ID_TABEL:
        if tabel not in target or "id" not in target[tabel]:
            continue
        try:
            cur.execute(
                f"""select setval(pg_get_serial_sequence('"{tabel}"','id'),
                                   coalesce((select max(id) from "{tabel}"), 1))"""
            )
            pg.commit()
        except Exception as e:
            pg.rollback()
            print(f"  sequence {tabel}: dilewati ({str(e)[:80]})")

    cur.close()
    pg.close()
    lite.close()
    print(f"Selesai. Total {total} baris disalin.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())