import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import {
  api, fmtAngka, fmtDesimal, fmtTanggal, fmtTanggalPendek, fmtWaktu, KELAS_SENTIMEN, SENTIMEN_WARNA,
} from '../api/client'
import type { Ringkasan } from '../api/types'
import MiniPeta from '../components/MiniPeta'
import {
  CHART_AXIS_LINE, CHART_AXIS_TICK, CHART_CURSOR, CHART_TOOLTIP_ITEM, CHART_TOOLTIP_LABEL,
  CHART_TOOLTIP_STYLE,
} from '../lib/chartTheme'

export default function RuangKendali() {
  const [r, setR] = useState<Ringkasan | null>(null)
  const [galat, setGalat] = useState('')

  useEffect(() => {
    const ac = new AbortController()
    api
      .get<Ringkasan>('/api/v1/ringkasan', { signal: ac.signal })
      .then(setR)
      .catch((e) => {
        if ((e as Error).name !== 'AbortError') setGalat((e as Error).message)
      })
    return () => ac.abort()
  }, [])

  if (galat) return <div className="pesan-galat">{galat}</div>
  if (!r) return <div className="muat">Memuat ruang kendali…</div>

  const k30 = r.kabupaten.tiga_puluh_hari
  const kritis = r.isu.filter((i) => i.tingkat === 'kritis')
  const dataHarian = r.harian.map((h) => ({ ...h, nama: fmtTanggalPendek(h.tanggal) }))
  const dataSentimen = (['positif', 'netral', 'negatif'] as const).map((s) => ({
    nama: s.charAt(0).toUpperCase() + s.slice(1),
    nilai: k30[s],
    warna: SENTIMEN_WARNA[s],
  }))
  const totalLokasi = Object.values(r.presisi_30).reduce((a, b) => a + b, 0)
  const terikat = (r.presisi_30.T1 ?? 0) + (r.presisi_30.T2 ?? 0) + (r.presisi_30.T3 ?? 0)

  return (
    <div className="space-y-4">
      <div className="flex items-baseline justify-between flex-wrap gap-2">
        <h1 className="text-lg font-bold">Ruang Kendali</h1>
        <span className="text-xs teks-redup">
          sinkron terakhir {fmtWaktu(r.sinkron.terakhir)} ({r.sinkron.status ?? '—'})
        </span>
      </div>

      <div className="kartu kartu-sorot flex flex-col sm:flex-row gap-2 sm:gap-3 items-start">
        <span className="chip bg-sigap-600 text-white border-transparent shrink-0">Data nyata, bukan contoh</span>
        <p className="text-xs teks-sekunder m-0 leading-relaxed">
          {r.jumlah_total.toLocaleString('id-ID')} berita tersimpan (rentang {fmtTanggal(r.rentang.awal)} –{' '}
          {fmtTanggal(r.rentang.akhir)}); sinkron terakhir {fmtWaktu(r.sinkron.terakhir)} ({r.sinkron.status ?? '—'}).
          Sentimen &amp; topik dinilai leksikon + model bahasa, koreksi analis selalu diutamakan — lihat{' '}
          <Link className="underline font-semibold" to="/metodologi">
            Metodologi
          </Link>
          .
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <KartuKpi
          label="Berita 30 hari"
          nilai={fmtAngka(k30.jumlah)}
          desc={`≈ ${fmtDesimal(k30.jumlah / 30)}/hari · arsip ${fmtAngka(r.jumlah_total)}`}
          spark={r.harian.map((h) => h.jumlah)}
        />
        <KartuKpi
          label="Masuk hari ini"
          nilai={fmtAngka(r.kabupaten.hari_ini)}
          desc={`7 hari ${fmtAngka(r.kabupaten.tujuh_hari.jumlah)} berita`}
          warna
          spark={r.harian.map((h) => h.negatif)}
        />
        <KartuKpi
          label="Negatif 30 hari"
          nilai={fmtAngka(k30.negatif)}
          desc={`${fmtDesimal(k30.persen_negatif)}% dari ${fmtAngka(k30.jumlah)}`}
          warna
        />
        <KartuKpi
          label="Isu kritis"
          nilai={fmtAngka(kritis.length)}
          desc={kritis[0] ? kritis[0].topik.slice(0, 36) : 'tidak ada klaster kritis'}
        />
        <KartuKpi
          label="Belum terpetakan"
          nilai={`${fmtAngka(k30.jumlah - terikat)} (${fmtDesimal(100 - (terikat / Math.max(1, totalLokasi || k30.jumlah)) * 100)}%)`}
          desc={`T1 ${r.presisi_30.T1 ?? 0} · T2 ${r.presisi_30.T2 ?? 0} · T3 ${r.presisi_30.T3 ?? 0}`}
        />
      </div>

      <div className="grid lg:grid-cols-3 gap-3">
        <div className="kartu lg:col-span-2">
          <h3 className="kartu-judul">
            Volume pemberitaan 14 hari{' '}
            <span className="r">{fmtAngka(r.harian.reduce((a, h) => a + h.jumlah, 0))} berita</span>
          </h3>
          <div className="h-56">
            <ResponsiveContainer>
              <BarChart data={dataHarian}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--sk-chart-grid)" />
                <XAxis
                  dataKey="nama"
                  tick={CHART_AXIS_TICK}
                  axisLine={CHART_AXIS_LINE}
                  tickLine={false}
                  interval="preserveStartEnd"
                />
                <YAxis
                  tick={CHART_AXIS_TICK}
                  axisLine={false}
                  tickLine={false}
                  allowDecimals={false}
                  width={30}
                />
                <Tooltip
                  cursor={CHART_CURSOR}
                  contentStyle={CHART_TOOLTIP_STYLE}
                  labelStyle={CHART_TOOLTIP_LABEL}
                  itemStyle={CHART_TOOLTIP_ITEM}
                />
                <Bar dataKey="positif" name="Positif" stackId="a" fill={SENTIMEN_WARNA.positif} />
                <Bar dataKey="netral" name="Netral" stackId="a" fill={SENTIMEN_WARNA.netral} />
                <Bar dataKey="negatif" name="Negatif" stackId="a" fill={SENTIMEN_WARNA.negatif} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">
            Komposisi sentimen <span className="r">30 hari</span>
          </h3>
          <div className="h-52 flex items-center">
            <ResponsiveContainer>
              <PieChart>
                <Pie
                  data={dataSentimen.filter((d) => d.nilai > 0)}
                  dataKey="nilai"
                  nameKey="nama"
                  innerRadius={45}
                  outerRadius={72}
                  paddingAngle={2}
                  stroke="var(--sk-card)"
                  strokeWidth={2}
                >
                  {dataSentimen
                    .filter((d) => d.nilai > 0)
                    .map((d) => (
                      <Cell key={d.nama} fill={d.warna} />
                    ))}
                </Pie>
                <Tooltip
                  contentStyle={CHART_TOOLTIP_STYLE}
                  labelStyle={CHART_TOOLTIP_LABEL}
                  itemStyle={CHART_TOOLTIP_ITEM}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="flex justify-center gap-3 text-xs flex-wrap">
            {dataSentimen.map((d) => (
              <span key={d.nama} className="flex items-center gap-1.5 teks-sekunder">
                <i className="w-2.5 h-2.5 rounded-full inline-block" style={{ background: d.warna }} />
                {d.nama} <b className="tabular-nums text-[var(--sk-fg)]">{fmtAngka(d.nilai)}</b>
              </span>
            ))}
          </div>
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-3">
        <div className="kartu">
          <h3 className="kartu-judul">
            Topik terbanyak <span className="r">30 hari</span>
          </h3>
          <DaftarBaris data={r.per_topik_30.slice(0, 8)} />
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">
            Sumber terbanyak <span className="r">30 hari</span>
          </h3>
          <DaftarBaris data={r.per_media_30.slice(0, 8)} />
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">
            OPD paling diberitakan <span className="r">30 hari</span>
          </h3>
          <DaftarBaris data={r.per_opd_30.slice(0, 8)} />
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-3">
        <div className="kartu">
          <h3 className="kartu-judul">
            Isu prioritas{' '}
            <span className="r">
              <Link className="hover:underline" to="/isu">
                lihat semua →
              </Link>
            </span>
          </h3>
          <div className="space-y-2">
            {r.isu.slice(0, 5).map((i) => (
              <div
                key={i.topik}
                className="flex items-center gap-3 border-b border-[var(--sk-line-2)] pb-2 last:border-0 last:pb-0"
              >
                <span
                  className={`chip ${
                    i.tingkat === 'kritis'
                      ? 'bg-rose-100 text-rose-900 border-rose-200 dark:bg-rose-950/70 dark:text-rose-200 dark:border-rose-800/60'
                      : i.tingkat === 'perhatian'
                        ? 'bg-amber-100 text-amber-900 border-amber-200 dark:bg-amber-950/70 dark:text-amber-200 dark:border-amber-800/60'
                        : 'bg-sky-100 text-sky-900 border-sky-200 dark:bg-sky-950/70 dark:text-sky-200 dark:border-sky-800/60'
                  }`}
                >
                  {i.tingkat}
                </span>
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-medium truncate">{i.topik}</div>
                  <div className="text-[11px] teks-redup">
                    {fmtAngka(i.jumlah)} berita · {fmtAngka(i.negatif)} negatif · {i.opd}
                  </div>
                </div>
                <span className="text-xs teks-redup whitespace-nowrap">{fmtTanggal(i.terbaru)}</span>
              </div>
            ))}
            {!r.isu.length && <div className="muat">Tidak ada klaster isu aktif.</div>}
          </div>
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">
            Pemetaan lokasi{' '}
            <span className="r">
              <Link to="/peta" className="hover:underline">
                buka peta →
              </Link>
            </span>
          </h3>
          <MiniPeta tinggi={220} />
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">Kesehatan sumber data</h3>
          <div className="space-y-1.5">
            {r.sumber
              .filter((s) => s.aktif)
              .slice(0, 8)
              .map((s) => (
                <div key={s.nama} className="flex items-center gap-2 text-sm">
                  <span
                    className={`w-2 h-2 rounded-full inline-block shrink-0 ${
                      s.terakhir_sync &&
                      Date.now() - new Date(s.terakhir_sync).getTime() < (s.interval_jam + 4) * 3600e3
                        ? 'bg-emerald-500'
                        : 'bg-amber-500'
                    }`}
                  />
                  <span className="flex-1 min-w-0 truncate">{s.nama}</span>
                  <span className="text-[11px] teks-redup whitespace-nowrap">
                    {s.jumlah_terakhir} item · {fmtWaktu(s.terakhir_sync)}
                  </span>
                </div>
              ))}
          </div>
          <div className="text-[11px] teks-redup mt-3">
            Jadwal pipeline {r.jadwal.pipeline} WIB · laporan {r.jadwal.laporan} WIB
          </div>
        </div>
      </div>

      <div className="kartu">
        <h3 className="kartu-judul">Berita negatif paling mendesak</h3>
        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr>
                <th>Judul</th>
                <th>Media</th>
                <th>Tanggal</th>
                <th>Topik</th>
                <th>Lokasi</th>
                <th className="text-right">Urgensi</th>
              </tr>
            </thead>
            <tbody>
              {r.contoh_negatif.slice(0, 8).map((b, i) => (
                <tr key={i}>
                  <td className="max-w-md">
                    <a className="hover:underline" href={b.tautan || '#'} target="_blank" rel="noopener noreferrer">
                      {b.judul}
                    </a>
                  </td>
                  <td>{b.media}</td>
                  <td className="whitespace-nowrap teks-redup">{fmtTanggal(b.tanggal)}</td>
                  <td className="max-w-40 truncate">{b.topik}</td>
                  <td>{b.lokasi || '—'}</td>
                  <td className="text-right font-semibold tabular-nums">{b.urgensi ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

function KartuKpi({
  label,
  nilai,
  desc,
  warna,
  spark,
}: {
  label: string
  nilai: string
  desc: string
  warna?: boolean
  spark?: number[]
}) {
  const maks = Math.max(1, ...(spark ?? [1]))
  return (
    <div className={`kartu ${warna ? 'border-sigap-300 dark:border-sigap-700/70' : ''}`}>
      <div className="kpi-l">{label}</div>
      <div className={`kpi-v mt-1 ${warna ? 'text-sigap-600 dark:text-sigap-400' : ''}`}>{nilai}</div>
      <div className="text-[11px] teks-redup mt-1">{desc}</div>
      {spark && spark.length > 0 && (
        <div className="flex items-end gap-[2px] h-7 mt-2">
          {spark.map((n, i) => (
            <i
              key={i}
              className="flex-1 bg-stone-300 dark:bg-stone-700 rounded-sm"
              style={{ height: `${Math.max(8, (n / maks) * 100)}%` }}
            />
          ))}
        </div>
      )}
    </div>
  )
}

function DaftarBaris({ data }: { data: [string, number][] }) {
  const maks = Math.max(1, ...data.map(([, n]) => n))
  return (
    <div className="space-y-2">
      {data.map(([nama, n]) => (
        <div key={nama}>
          <div className="flex justify-between text-xs mb-0.5">
            <span className="truncate teks-sekunder">{nama}</span>
            <b className="tabular-nums">{fmtAngka(n)}</b>
          </div>
          <div className="h-1.5 bg-[var(--sk-soft)] rounded-full overflow-hidden">
            <div className="h-full bg-sigap-500 rounded-full" style={{ width: `${(n / maks) * 100}%` }} />
          </div>
        </div>
      ))}
      {!data.length && <div className="muat">Belum ada data.</div>}
    </div>
  )
}

export { KELAS_SENTIMEN }
