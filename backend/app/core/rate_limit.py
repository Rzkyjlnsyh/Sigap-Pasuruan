"""Pembatas laju (rate limiting) in-process dengan pembersihan berkala.

Perbaiki B4 repo lama: entri lama dan kunci IP yang tidak lagi aktif dibersihkan
berkala sehingga memori tidak tumbuh tanpa batas. Untuk instalasi multi-worker,
gunakan limit_req nginx (lihat deploy/nginx.conf) sebagai lapis pertama.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field


@dataclass
class _Bucket:
    peristiwa: deque[float] = field(default_factory=deque)


class RateLimiter:
    """Jendela geser: maks `n` peristiwa per `detik` per kunci (mis. per IP / per akun)."""

    def __init__(self, maks: int, detik: float, bersihkan_tiap: float = 300.0) -> None:
        self.maks = maks
        self.detik = detik
        self._data: dict[str, _Bucket] = defaultdict(_Bucket)
        self._kunci = threading.Lock()
        self._terakhir_bersih = time.monotonic()
        self._bersihkan_tiap = bersihkan_tiap

    def _bersihkan(self, kini: float) -> None:
        if kini - self._terakhir_bersih < self._bersihkan_tiap:
            return
        self._terakhir_bersih = kini
        batas = time.monotonic() - self.detik
        for k in list(self._data):
            p = self._data[k].peristiwa
            while p and p[0] < batas:
                p.popleft()
            if not p:
                del self._data[k]

    def boleh(self, kunci: str, n: int = 1) -> bool:
        """Catat `n` peristiwa; True bila masih di bawah batas."""
        with self._kunci:
            kini = time.monotonic()
            self._bersihkan(kini)
            b = self._data[kunci]
            batas = kini - self.detik
            while b.peristiwa and b.peristiwa[0] < batas:
                b.peristiwa.popleft()
            if len(b.peristiwa) + n > self.maks:
                return False
            for _ in range(n):
                b.peristiwa.append(kini)
            return True

    def sisip(self, kunci: str) -> int:
        """Sisa kuota kunci (diagnostik)."""
        with self._kunci:
            b = self._data.get(kunci)
            if not b:
                return self.maks
            batas = time.monotonic() - self.detik
            return max(0, self.maks - sum(1 for t in b.peristiwa if t >= batas))


# Pembatas global proses — dipakai middleware & endpoint login.
# Nilai bawaan: login 10 percobaan / 15 menit / IP, API 240 permintaan / menit / IP.
# Bisa diubah lewat environment (SIGAP_BATAS_LOGIN / SIGAP_BATAS_API) tanpa mengubah kode.
def _batas() -> tuple[int, int]:
    try:
        from app.config import get_settings

        st = get_settings()
        return max(1, int(st.batas_login)), max(1, int(st.batas_api))
    except Exception:      # konfigurasi rusak tidak boleh mematikan aplikasi
        return 10, 240


_batas_login, _batas_api = _batas()
limiter_login = RateLimiter(maks=_batas_login, detik=900)
limiter_api = RateLimiter(maks=_batas_api, detik=60)
