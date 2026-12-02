"""Tes penemuan akun: ekstraksi HTML lokal + aturan templat portal + dedup + guard SSRF.

Situs eksternal TIDAK diakses — logika diuji lewat fungsi murni & simulator HTML.
"""
from __future__ import annotations

import pytest

from app.services.discovery import _host_eksternal, _tautan_sosmed
from app.services.social_monitor import normal_username

HTML_OPD = """
<html><body>
  <a href="https://www.instagram.com/dinkes.kabpas/">Instagram</a>
  <a href="https://www.tiktok.com/@diskominfokabpas">TikTok</a>
  <a href="https://www.youtube.com/@ILOVEPASTV">YouTube</a>
  <a href="https://instagram.com/p/C8xYz123/">postingan (bukan profil — diabaikan)</a>
  <a href="https://facebook.com/sharer/sharer.php">share (diabaikan)</a>
</body></html>
"""


def test_ekstraksi_tautan_sosmed_dari_html():
    hasil = _tautan_sosmed(HTML_OPD)
    plat = {(p, u) for p, u, _ in hasil}
    assert ("instagram", "dinkes.kabpas") in plat
    assert ("tiktok", "diskominfokabpas") in plat
    assert ("youtube", "@ILOVEPASTV") in plat
    # halaman posting/share bukan profil akun
    assert all(not u.startswith(("C8xYz", "sharer")) for _, u, _ in hasil)


def test_ekstraksi_unik_per_halaman():
    ganda = HTML_OPD + HTML_OPD
    assert len(_tautan_sosmed(ganda)) == len(_tautan_sosmed(HTML_OPD))


def test_guard_ssrf_host_internal():
    assert _host_eksternal("http://127.0.0.1/x") is False
    assert _host_eksternal("http://169.254.169.254/meta") is False
    assert _host_eksternal("http://192.168.1.10/admin") is False


def test_normal_username_sudah_benar():
    assert normal_username("instagram", "@a.b") == "a.b"
    assert normal_username("youtube", "channel/UCabc") == "channel/UCabc"


@pytest.mark.parametrize("url", ["javascript:alert(1)", "", "bukan-url"])
def test_url_tidak_aman_ditolak(url):
    from app.core.security import url_aman

    assert url_aman(url) is False
