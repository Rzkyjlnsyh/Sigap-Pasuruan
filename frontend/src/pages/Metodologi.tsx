import { useEffect, useState } from 'react'
import { api, fmtWaktu } from '../api/client'
import type { Akurasi, Kesehatan, Ringkasan } from '../api/types'

export default function Metodologi() {
  const [r, setR] = useState<Ringkasan | null>(null)
  const [k, setK] = useState<Kesehatan | null>(null)
  const [ak, setAk] = useState<Akurasi | null>(null)
  useEffect(() => {
    api.get<Ringkasan>('/api/v1/ringkasan').then(setR).catch(() => {})
    api.get<Kesehatan>('/api/v1/admin/kesehatan').then(setK).catch(() => {})
    api.get<Akurasi>('/api/v1/akurasi').then(setAk).catch(() => {})
  }, [])
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Metodologi & Sumber Data</h1>
      <div className="grid lg:grid-cols-2 gap-3">
        <div className="kartu">
          <h3 className="kartu-judul">Cara data ini dibuat</h3>
          <ol className="list-decimal pl-5 space-y-2 text-sm text-stone-600 dark:text-stone-400">
            <li><b>Panen.</b> Sumber RSS & portal resmi ditarik otomatis sesuai interval masing-masing; setiap kata kunci pantauan menjadi umpan Google News tersendiri. Crawler sopan: jeda antar-permintaan, User-Agent resmi, batas ukuran & waktu, tolak alamat internal (guard SSRF).</li>
            <li><b>Relevansi.</b> Artikel wajib cocok salah satu kata kunci pantauan (frasa utuh atau semua kata muncul). Duplikasi dibuang dari judul ternormalisasi.</li>
            <li><b>Klasifikasi dua lapis.</b> Lapisan-1 leksikon kata kunci berbobot (gratis, cepat); lapisan-2 model bahasa (bawaan DeepSeek, bisa diganti vendor lain lewat SIGAP_LLM_*) untuk sentimen, urgensi 1–5, sasaran, lokasi & ringkasan — dengan cache, pencatatan token & biaya, dan batas biaya harian.</li>
            <li><b>Lokasi berjenjang.</b> T1 titik/POI → T2 desa/kelurahan → T3 kecamatan → T4 hanya "Pasuruan" (tidak dipaksakan ke peta). Gazetteer 24 kecamatan & 341 desa resmi.</li>
            <li><b>Koreksi manusia.</b> Label sentimen/topik/lokasi dapat dikoreksi analis; koreksi selalu mengalahkan label mesin di dasbor, ekspor, laporan & agen.</li>
            <li><b>Agen & laporan.</b> Peringatan krisis/kepatuhan/pagi/kesehatan di akhir tiap pipeline; laporan PDF & ekspor XLSX/CSV dari basis data.</li>
          </ol>
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">Keterbatasan yang perlu diketahui</h3>
          <ul className="list-disc pl-5 space-y-2 text-sm text-stone-600 dark:text-stone-400">
            <li>Sentimen otomatis dapat salah pada kalimat sindiran, sarkasme, atau kutipan. Temuan kritis <b>wajib</b> diverifikasi manusia sebelum jadi dasar tindakan.</li>
            <li>Pemetaan OPD/topik hasil pola otomatis — perlu koreksi analis sebelum dipakai menilai kinerja.</li>
            <li>Angka lokasi hanya mencakup berita yang menyebut nama wilayah; sisanya masuk antrean T4.</li>
            <li>Sosmed dipantau via API resmi (YouTube) + scraping publik berbatas; Instagram sering diblokir dari IP server, Facebook/X butuh login. Akun tanpa data tidak diberi nilai.</li>
            <li>Batas wilayah peta indikatif — bukan untuk penetapan batas resmi.</li>
            <li>Penilaian per OPD bersifat pemberitaan, bukan penilaian resmi individu/instansi.</li>
          </ul>
        </div>
      </div>
      <div className="grid lg:grid-cols-2 gap-3">
        <div className="kartu">
          <h3 className="kartu-judul">Daftar sumber yang ditarik <span className="r">{r?.sumber.filter((s) => s.aktif).length} aktif</span></h3>
          <div className="tblwrap"><table className="tabel">
            <thead><tr><th>Sumber</th><th>Jenis</th><th>Status</th><th className="text-right">Item terakhir</th></tr></thead>
            <tbody>{r?.sumber.map((s) => (
              <tr key={s.nama}><td>{s.nama}</td><td className="uppercase text-xs">{s.jenis}</td>
                <td>{s.aktif ? 'aktif' : 'mati'}</td><td className="text-right tabular-nums">{s.jumlah_terakhir}</td></tr>
            ))}</tbody>
          </table></div>
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">Mutu label — tinjauan analis <span className="r">target ≥300 sampel</span></h3>
          {ak ? (
            <div className="grid grid-cols-3 gap-3">
              {(['sentimen', 'topik', 'lokasi'] as const).map((m) => (
                <div key={m} className="border border-stone-200 dark:border-stone-800 rounded-xl p-3">
                  <div className="kpi-l capitalize">{m}</div>
                  <div className="kpi-v">{ak[m].persen != null ? `${ak[m].persen}%` : '—'}</div>
                  <div className="text-[11px] text-stone-400">{ak[m].ditinjau} ditinjau · {ak[m].benar} sesuai</div>
                  {m === 'sentimen' && ak.sentimen.recall_negatif != null && <div className="text-[11px] text-stone-500">recall negatif {ak.sentimen.recall_negatif}%</div>}
                </div>
              ))}
            </div>
          ) : <div className="muat">Belum ada tinjauan — analis meninjau label dari panel detail berita.</div>}
        </div>
      </div>
      {k && (
        <div className="kartu">
          <h3 className="kartu-judul">Kesehatan sistem <span className="r">job terakhir: {k.job.nama ?? '—'} {k.job.mulai ? `(${fmtWaktu(k.job.mulai)})` : ''}</span></h3>
          <div className="grid grid-cols-2 md:grid-cols-6 gap-3 text-center">
            {[['artikel', k.artikel], ['mentions', k.mentions], ['berlabel AI', k.berlabel_ai], ['negatif', k.negatif], ['sumber aktif', k.sumber_aktif], ['laporan', k.laporan]].map(([l, v]) => (
              <div key={l as string}><div className="kpi-l">{l}</div><div className="kpi-v">{(v as number).toLocaleString('id-ID')}</div></div>
            ))}
          </div>
          <div className="text-xs text-stone-500 mt-3">Pemakaian AI: {k.ai.panggilan.toLocaleString('id-ID')} panggilan · {k.ai.token_masuk.toLocaleString('id-ID')} token masuk · {k.ai.token_keluar.toLocaleString('id-ID')} token keluar · biaya total Rp {k.ai.biaya_total.toLocaleString('id-ID')} (hari ini Rp {k.ai.biaya_hari_ini.toLocaleString('id-ID')})</div>
        </div>
      )}
    </div>
  )
}
