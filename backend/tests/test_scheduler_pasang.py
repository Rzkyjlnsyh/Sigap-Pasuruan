"""Regresi: seluruh job terjadwal harus bisa didaftarkan (bug from_crontab day_of_week)."""
from apscheduler.schedulers.background import BackgroundScheduler

from app.scheduler import _cron_mingguan, _pasang_job


def test_cron_mingguan_hanya_minggu():
    assert _cron_mingguan("20 6 * * *") == "20 6 * * sun"


def test_semua_job_terdaftar_dengan_default():
    sch = BackgroundScheduler(timezone="Asia/Jakarta")
    _pasang_job(sch, {})
    ids = {j.id for j in sch.get_jobs()}
    assert any(i.startswith("laporan-mingguan-") for i in ids)
    assert len(ids) == 10
