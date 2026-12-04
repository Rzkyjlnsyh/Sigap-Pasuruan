import { useEffect, useMemo, useState } from 'react'
import { api, fmtTanggal, KELAS_SENTIMEN } from '../api/client'
import type { Berita, PetaData } from '../api/types'
import { muatGeo, PETA_VIEWBOX, proyeksikanPeta, type FiturGeo } from '../lib/geo'

export default function Pemetaan() {
  const [data, setData] = useState<PetaData | null>(null)
  const [geo, setGeo] = useState<FiturGeo[]>([])
  const [pilih, setPilih] = useState<string>('')
  const [galat, setGalat] = useState('')

  useEffect(() => {
    const ac = new AbortController()
    muatGeo(ac.signal).then(setGeo)
    api
      .get<PetaData>('/api/v1/peta?hari=30', { signal: ac.signal })
      .then(setData)
      .catch((e) => {
        if ((e as Error).name !== 'AbortError') setGalat((e as Error).message)
      })
    return () => ac.abort()
  }, [])

  const path = useMemo(() => proyeksikanPeta(geo, data), [geo, data])

  if (galat) return <div className="pesan-galat">{galat}</div>
  if (!data) return <div className="muat">Memuat peta…</div>
  const berlokasi = pilih ? data.berlokasi.filter((b) => b.lokasi === pilih) : data.berlokasi

  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">
        Peta Persebaran <span className="text-sm font-normal teks-redup">30 hari</span>
      </h1>
      <div className="grid lg:grid-cols-3 gap-3">
        <div className="kartu lg:col-span-2">
          <h3 className="kartu-judul">
            Sebaran isu per kecamatan <span className="r">klik wilayah untuk menyaring</span>
          </h3>
          {path.length ? (
            <svg viewBox={`0 0 ${PETA_VIEWBOX.w} ${PETA_VIEWBOX.h}`} className="w-full max-w-2xl mx-auto">
              {path.map((f) => (
                <path
                  key={f.kecamatan}
                  d={f.d}
                  fill={f.warna}
                  stroke={pilih === f.kecamatan ? 'var(--sk-map-active)' : 'var(--sk-map-stroke)'}
                  strokeWidth={pilih === f.kecamatan ? 2.2 : 0.7}
                  onClick={() => setPilih(pilih === f.kecamatan ? '' : f.kecamatan)}
                  className="cursor-pointer hover:opacity-85 transition-opacity"
                >
                  <title>
                    {f.kecamatan}: {f.jumlah} berita ({f.negatif} negatif)
                  </title>
                </path>
              ))}
              {path
                .filter((f) => f.negatif > 0)
                .map((f) => (
                  <circle
                    key={`pin-${f.kecamatan}`}
                    cx={f.cx}
                    cy={f.cy}
                    r={3.6}
                    fill="var(--sk-map-pin)"
                    stroke="var(--sk-map-pin-ring)"
                    strokeWidth={1.2}
                    className="pointer-events-none"
                  />
                ))}
            </svg>
          ) : (
            <div className="muat">Berkas peta belum tersedia — jalankan scripts/prepare_data.py.</div>
          )}
          <div className="flex gap-4 text-xs teks-redup flex-wrap mt-2">
            <span className="flex items-center gap-1.5">
              <i className="w-3 h-3 inline-block rounded" style={{ background: 'var(--sk-map-high)' }} />
              banyak
            </span>
            <span className="flex items-center gap-1.5">
              <i className="w-3 h-3 inline-block rounded" style={{ background: 'var(--sk-map-low)' }} />
              sedikit
            </span>
            <span className="flex items-center gap-1.5">
              <i
                className="w-3 h-3 inline-block rounded border border-[var(--sk-line)]"
                style={{ background: 'var(--sk-map-empty)' }}
              />
              tak ada berita
            </span>
            <span className="flex items-center gap-1.5">
              <i
                className="w-2.5 h-2.5 inline-block rounded-full border"
                style={{ background: 'var(--sk-map-pin)', borderColor: 'var(--sk-map-pin-ring)' }}
              />
              ada berita negatif
            </span>
          </div>
          <div className="text-[11px] teks-redup mt-2">
            Batas wilayah indikatif (BPS/Mendagri, MIT; garis pantai OpenStreetMap, ODbL) — bukan acuan penetapan batas resmi.
          </div>
        </div>
        <div className="kartu">
          <h3 className="kartu-judul">
            Presisi lokasi <span className="r">keyakinan pemetaan</span>
          </h3>
          <div className="space-y-1.5 text-sm">
            {['T1', 'T2', 'T3', 'T4'].map((t) => (
              <div key={t} className="flex justify-between border-b border-[var(--sk-line-2)] pb-1.5">
                <span>
                  <b>{t}</b> —{' '}
                  {t === 'T1'
                    ? 'titik/POI'
                    : t === 'T2'
                      ? 'desa/kelurahan'
                      : t === 'T3'
                        ? 'kecamatan'
                        : 'kabupaten (belum pasti)'}
                </span>
                <b className="tabular-nums">{data.presisi[t] ?? 0}</b>
              </div>
            ))}
          </div>
          {pilih && (
            <div className="pesan-ok mt-3">
              Saringan aktif: {pilih} —{' '}
              <button type="button" className="underline font-semibold" onClick={() => setPilih('')}>
                hapus
              </button>
            </div>
          )}
        </div>
      </div>
      <div className="kartu">
        <h3 className="kartu-judul">
          Berita ber-lokasi {pilih && <span className="r">di {pilih}</span>}
        </h3>
        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr>
                <th>Tanggal</th>
                <th>Judul</th>
                <th>Media</th>
                <th>Sentimen</th>
                <th>Lokasi</th>
              </tr>
            </thead>
            <tbody>
              {berlokasi.slice(0, 40).map((b) => (
                <Baris key={b.id} b={b} />
              ))}
            </tbody>
          </table>
        </div>
        {!berlokasi.length && <div className="muat">Belum ada berita terpetakan pada periode ini.</div>}
      </div>
      <div className="kartu">
        <h3 className="kartu-judul">
          Antrean keputusan analis — lokasi belum jelas (T4) <span className="r">{data.antrean_t4.length}</span>
        </h3>
        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr>
                <th>Tanggal</th>
                <th>Judul</th>
                <th>Media</th>
                <th>Sentimen</th>
              </tr>
            </thead>
            <tbody>
              {data.antrean_t4.slice(0, 30).map((b) => (
                <Baris key={b.id} b={b} singkat />
              ))}
            </tbody>
          </table>
        </div>
        {!data.antrean_t4.length && <div className="muat">Semua berita 30 hari sudah terikat lokasi jelas.</div>}
      </div>
    </div>
  )
}

function Baris({ b, singkat }: { b: Berita; singkat?: boolean }) {
  return (
    <tr>
      <td className="whitespace-nowrap text-xs teks-redup">{fmtTanggal(b.tanggal)}</td>
      <td className="max-w-md">
        <a className="hover:underline" href={b.tautan || '#'} target="_blank" rel="noopener noreferrer">
          {b.judul}
        </a>
      </td>
      <td className="text-xs">{b.media}</td>
      <td>
        <span className={`chip ${KELAS_SENTIMEN[b.sentimen] ?? ''}`}>{b.sentimen}</span>
      </td>
      {!singkat && (
        <td className="text-xs">
          {b.lokasi} <span className="teks-redup">({b.presisi})</span>
        </td>
      )}
    </tr>
  )
}
