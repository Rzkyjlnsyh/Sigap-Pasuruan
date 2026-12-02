"""Pengiriman notifikasi: email (SMTP), Telegram Bot API, WhatsApp gateway."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

import httpx

from app.config import get_settings
from app.core.security import url_aman

log = logging.getLogger("sigap.notifier")


def _daftar(nilai: str | None) -> list[str]:
    return [x.strip() for x in (nilai or "").replace(";", ",").split(",") if x.strip()]


def kirim_email(tujuan: list[str], judul: str, isi: str) -> str | None:
    st = get_settings()
    if not st.smtp_host or not tujuan:
        return None
    m = EmailMessage()
    m["Subject"] = "[SIGAP] " + judul
    m["From"] = st.smtp_from or st.smtp_user
    m["To"] = ", ".join(tujuan)
    m.set_content(isi)
    with smtplib.SMTP(st.smtp_host, st.smtp_port, timeout=30) as s:
        s.starttls()
        if st.smtp_user:
            s.login(st.smtp_user, st.smtp_pass)
        s.send_message(m)
    return f"email:{len(tujuan)}"


def kirim_telegram(tujuan: list[str], teks: str) -> str | None:
    st = get_settings()
    if not st.telegram_token or not tujuan:
        return None
    with httpx.Client(timeout=30.0) as klien:
        for chat in tujuan:
            klien.post(
                f"{st.telegram_api_base}/bot{st.telegram_token}/sendMessage",
                data={"chat_id": chat, "text": teks[:4000], "disable_web_page_preview": "true"},
            )
    return f"telegram:{len(tujuan)}"


def kirim_telegram_dokumen(chat_id: str, path: str, caption: str) -> None:
    """sendDocument multipart untuk PDF Kabar Pagi."""
    st = get_settings()
    nama = path.replace("\\", "/").rsplit("/", 1)[-1]
    with open(path, "rb") as f, httpx.Client(timeout=60.0) as klien:
        r = klien.post(
            f"{st.telegram_api_base}/bot{st.telegram_token}/sendDocument",
            data={"chat_id": chat_id, "caption": caption[:1024]},
            files={"document": (nama, f, "application/pdf")},
        )
        if not r.json().get("ok"):
            raise RuntimeError(str(r.json())[:200])


def kirim_wa(tujuan: list[str], teks: str) -> str | None:
    st = get_settings()
    if not st.wa_webhook or not tujuan:
        return None
    if not url_aman(st.wa_webhook):
        raise ValueError("SIGAP_WA_WEBHOOK harus http(s)")
    headers = {"Content-Type": "application/json"}
    if st.wa_token:
        headers["Authorization"] = "Bearer " + st.wa_token
    with httpx.Client(timeout=30.0) as klien:
        for nomor in tujuan:
            klien.post(st.wa_webhook, json={"to": nomor, "message": teks[:4000]}, headers=headers)
    return f"wa:{len(tujuan)}"


def kirim_satu(kanal: tuple[list[str], list[str], list[str]], judul: str, isi: str, tautan: str = "") -> tuple[list[str], list[str]]:
    """Kirim satu pesan ke kanal (email, telegram, wa). Kembalikan (hasil, galat)."""
    teks = f"{judul}\n\n{isi}{chr(10) + chr(10) + tautan if tautan else ''}"
    email, tg, wa = kanal
    hasil: list[str] = []
    galat: list[str] = []
    for fn, args in ((kirim_email, (email, judul, teks)), (kirim_telegram, (tg, teks)), (kirim_wa, (wa, teks))):
        try:
            r = fn(*args)
            if r:
                hasil.append(r)
        except Exception as e:
            galat.append(f"{fn.__name__.replace('kirim_', '')}: {str(e)[:100]}")
    return hasil, galat
