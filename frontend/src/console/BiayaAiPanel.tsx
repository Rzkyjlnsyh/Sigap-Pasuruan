import { useEffect, useState } from 'react'
import { Coins, Cpu, RefreshCw } from 'lucide-react'
import { api, fmtAngka, fmtWaktu } from '../api/client'

interface TugasRincian {
  tugas: string
  label: string
  panggilan: number
  item: number
  biaya_idr: number
}

interface KlienBiaya {
  klien_id: number
  kode: string
  nama: string
  batas_harian: number
  biaya_hari_ini: number
  persen_harian: number
  biaya_periode: number
  panggilan: number
  item: number
  token_masuk: number
  token_keluar: number
  rincian_tugas: TugasRincian[]
}

interface RiwayatAi {
  id: number
  waktu: string
  klien_id: number | null
  klien: string
  tugas: string
  label_tugas: string
  model: string
  jumlah_item: number
  token_masuk: number
  token_keluar: number
  biaya_idr: number
  status: string
  pesan: string
}

interface ResBiayaAi {
  hari: number
  ringkasan: {
    biaya_hari_ini: number
    biaya_periode: number
    total_panggilan: number
    total_item: number
    total_token_masuk: number
    total_token_keluar: number
  }
  per_klien: KlienBiaya[]
  riwayat: RiwayatAi[]
}

const fmtRp = (n: number) => `Rp ${fmtAngka(Math.round(n))}`

export function BiayaAiPanel() {
  const [hari, setHari] = useState(30)
  const [klienId, setKlienId] = useState('')
  const [data, setData] = useState<ResBiayaAi | null>(null)
  const [muatUlang, setMuatUlang] = useState(0)

  useEffect(() => {
    const ac = new AbortController()
    const p = new URLSearchParams({ hari: String(hari) })
    if (klienId) p.set('klien_id', klienId)
    api
      .get<ResBiayaAi>(`/api/v1/pemilik/biaya-ai?${p}`, { signal: ac.signal })
      .then(setData)
      .catch(() => {})
    return () => ac.abort()
  }, [hari, klienId, muatUlang])

  return (
    <div className="space-y-4">
      <div className="kartu space-y-4">
        <div className="kartu-judul flex-wrap !mb-0">
          <span className="flex items-center gap-2">
            <Coins className="w-4 h-4" /> Monitoring Biaya &amp; Penggunaan AI per Tenant
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="inp !py-1 text-xs max-w-36"
              value={hari}
              onChange={(e) => setHari(Number(e.target.value))}
            >
              <option value={1}>24 jam terakhir</option>
              <option value={7}>7 hari terakhir</option>
              <option value={30}>30 hari terakhir</option>
              <option value={90}>90 hari terakhir</option>
            </select>
            <select
              className="inp !py-1 text-xs max-w-48"
              value={klienId}
              onChange={(e) => setKlienId(e.target.value)}
            >
              <option value="">Semua tenant</option>
              {data?.per_klien
                .filter((k) => k.klien_id > 0)
                .map((k) => (
                  <option key={k.klien_id} value={k.klien_id}>
                    {k.nama}
                  </option>
                ))}
            </select>
            <button type="button" className="btn btn-sm" onClick={() => setMuatUlang((n) => n + 1)}>
              <RefreshCw className="w-3.5 h-3.5" aria-hidden /> Muat Ulang
            </button>
          </div>
        </div>

        {data && (
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="rounded-lg border p-3" style={{ borderColor: 'var(--garis)' }}>
              <div className="text-xs teks-redup">Biaya AI Hari Ini</div>
              <div className="text-lg font-bold mt-0.5">{fmtRp(data.ringkasan.biaya_hari_ini)}</div>
            </div>
            <div className="rounded-lg border p-3" style={{ borderColor: 'var(--garis)' }}>
              <div className="text-xs teks-redup">Total Biaya ({data.hari} Hari)</div>
              <div className="text-lg font-bold mt-0.5">{fmtRp(data.ringkasan.biaya_periode)}</div>
            </div>
            <div className="rounded-lg border p-3" style={{ borderColor: 'var(--garis)' }}>
              <div className="text-xs teks-redup">Panggilan &amp; Item Dinilai</div>
              <div className="text-lg font-bold mt-0.5">
                {fmtAngka(data.ringkasan.total_panggilan)}x · {fmtAngka(data.ringkasan.total_item)} item
              </div>
            </div>
            <div className="rounded-lg border p-3" style={{ borderColor: 'var(--garis)' }}>
              <div className="text-xs teks-redup">Total Token (Masuk / Keluar)</div>
              <div className="text-sm font-bold mt-1">
                {fmtAngka(data.ringkasan.total_token_masuk)} / {fmtAngka(data.ringkasan.total_token_keluar)}
              </div>
            </div>
          </div>
        )}

        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr>
                <th>Tenant / Klien</th>
                <th>Kuota Hari Ini</th>
                <th>Total ({hari} Hari)</th>
                <th>Token (In / Out)</th>
                <th>Rincian Kegunaan AI</th>
              </tr>
            </thead>
            <tbody>
              {data?.per_klien.map((k) => (
                <tr key={k.klien_id}>
                  <td>
                    <div className="font-semibold text-sm">{k.nama}</div>
                    <div className="text-xs teks-redup font-mono">{k.kode}</div>
                  </td>
                  <td className="text-xs min-w-40">
                    <div className="flex justify-between">
                      <b>{fmtRp(k.biaya_hari_ini)}</b>
                      <span className="teks-redup">
                        {k.batas_harian > 0 ? `/ ${fmtRp(k.batas_harian)}` : '—'}
                      </span>
                    </div>
                    {k.batas_harian > 0 && (
                      <div className="w-full h-1.5 rounded-full bg-slate-200 dark:bg-slate-800 mt-1 overflow-hidden">
                        <div
                          className={`h-full ${
                            k.persen_harian >= 90
                              ? 'bg-rose-500'
                              : k.persen_harian >= 60
                                ? 'bg-amber-500'
                                : 'bg-emerald-500'
                          }`}
                          style={{ width: `${Math.min(100, k.persen_harian)}%` }}
                        />
                      </div>
                    )}
                  </td>
                  <td className="text-xs whitespace-nowrap">
                    <div className="font-semibold">{fmtRp(k.biaya_periode)}</div>
                    <div className="teks-redup">
                      {fmtAngka(k.panggilan)} panggilan · {fmtAngka(k.item)} item
                    </div>
                  </td>
                  <td className="text-xs whitespace-nowrap font-mono">
                    {fmtAngka(k.token_masuk)} / {fmtAngka(k.token_keluar)}
                  </td>
                  <td className="text-xs">
                    {k.rincian_tugas.length ? (
                      <div className="flex flex-wrap gap-1">
                        {k.rincian_tugas.map((t) => (
                          <span key={t.tugas} className="chip">
                            {t.label}: {fmtRp(t.biaya_idr)} ({t.item} item)
                          </span>
                        ))}
                      </div>
                    ) : (
                      <span className="teks-redup">Belum ada pemakaian pada periode ini</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!data && <div className="muat">Memuat data biaya AI per tenant…</div>}
      </div>

      <div className="kartu">
        <div className="kartu-judul">
          <span className="flex items-center gap-2">
            <Cpu className="w-4 h-4" /> Riwayat Panggilan AI Terbaru
          </span>
          <span className="r">{data ? `${data.riwayat.length} catatan terbaru` : ''}</span>
        </div>
        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr>
                <th>Waktu (WIB)</th>
                <th>Tenant</th>
                <th>Kegunaan / Tugas</th>
                <th>Model</th>
                <th>Item &amp; Token</th>
                <th>Biaya</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {data?.riwayat.map((r) => (
                <tr key={r.id}>
                  <td className="text-xs whitespace-nowrap">{fmtWaktu(r.waktu)}</td>
                  <td className="text-xs font-medium">{r.klien}</td>
                  <td className="text-xs">{r.label_tugas}</td>
                  <td className="text-xs font-mono">{r.model}</td>
                  <td className="text-xs whitespace-nowrap">
                    {r.jumlah_item} item · {fmtAngka(r.token_masuk)}/{fmtAngka(r.token_keluar)} tok
                  </td>
                  <td className="text-xs whitespace-nowrap font-semibold">{fmtRp(r.biaya_idr)}</td>
                  <td>
                    <span
                      className={`chip ${
                        r.status === 'sukses'
                          ? 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/70 dark:text-emerald-200'
                          : 'bg-rose-100 text-rose-900 dark:bg-rose-950/70 dark:text-rose-200'
                      }`}
                    >
                      {r.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {data && !data.riwayat.length && (
          <div className="muat">Belum ada panggilan AI pada periode ini.</div>
        )}
      </div>
    </div>
  )
}
