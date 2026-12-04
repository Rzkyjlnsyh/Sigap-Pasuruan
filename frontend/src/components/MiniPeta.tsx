/** Mini-peta choropleth (dipakai di Ruang Kendali). Proyeksi equirectangular lokal — tanpa CDN. */
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { PetaData } from '../api/types'
import { muatGeo, PETA_VIEWBOX, proyeksikanPeta, type FiturGeo } from '../lib/geo'

export { muatGeo }

export default function MiniPeta({ tinggi = 260 }: { tinggi?: number }) {
  const [geo, setGeo] = useState<FiturGeo[]>([])
  const [data, setData] = useState<PetaData | null>(null)

  useEffect(() => {
    const ac = new AbortController()
    muatGeo(ac.signal).then(setGeo)
    api.get<PetaData>('/api/v1/peta?hari=30', { signal: ac.signal }).then(setData).catch(() => {})
    return () => ac.abort()
  }, [])

  const path = useMemo(() => proyeksikanPeta(geo, data), [geo, data])

  return (
    <div>
      {path.length ? (
        <Link to="/peta" title="Buka Peta Persebaran">
          <svg
            viewBox={`0 0 ${PETA_VIEWBOX.w} ${PETA_VIEWBOX.h}`}
            style={{ maxHeight: tinggi }}
            className="w-full hover:opacity-90 transition"
          >
            {path.map((f) => (
              <path
                key={f.kecamatan}
                d={f.d}
                fill={f.warna}
                stroke="var(--sk-map-stroke)"
                strokeWidth={0.7}
              >
                <title>
                  {f.kecamatan}: {f.jumlah} berita ({f.negatif} negatif)
                </title>
              </path>
            ))}
          </svg>
        </Link>
      ) : (
        <div className="muat">Peta memuat…</div>
      )}
      <div className="flex gap-4 text-[11px] teks-redup flex-wrap mt-2">
        <span className="flex items-center gap-1.5">
          <i className="w-3 h-3 inline-block rounded" style={{ background: 'var(--sk-map-high)' }} />
          banyak berita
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
          tak ada
        </span>
      </div>
    </div>
  )
}
