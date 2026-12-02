import { useCallback, useEffect, useState } from 'react'
import { api, fmtTanggal, fmtWaktu, KELAS_SENTIMEN } from '../api/client'
import type { ItemIsu } from '../api/types'
import { useSesi } from '../App'

const STATUS = ['baru', 'ditinjau', 'ditugaskan', 'ditangani', 'selesai', 'diabaikan']

export default function Isu() {
  const { bolehUbah } = useSesi()
  const bolehEdit = bolehUbah('isu')
  const [items, setItems] = useState<ItemIsu[]>([])
  const [statusSah, setStatusSah] = useState<string[]>(STATUS)
  const [filter, setFilter] = useState('semua')
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [galat, setGalat] = useState('')

  const muat = useCallback(async () => {
    try {
      const j = await api.get<{ status: string[]; items: ItemIsu[] }>('/api/v1/isu')
      setItems(j.items)
      if (j.status?.length) setStatusSah(j.status)
    } catch (e) { setGalat((e as Error).message) }
  }, [])
  useEffect(() => { muat() }, [muat])

  async function simpan(topik: string, form: HTMLFormElement) {
    const f = new FormData(form)
    try {
      await api.post('/api/v1/isu', {
        topik, status: f.get('status'), opd_tujuan: f.get('opd_tujuan') || '',
        catatan: f.get('catatan') || '', bukti_url: f.get('bukti_url') || '',
      })
      setPesan({ ok: true, teks: `Tindak lanjut "${topik}" tersimpan dan tercatat di riwayat.` })
      muat()
    } catch (e) {
      setPesan({ ok: false, teks: (e as Error).message })
    }
  }

  const tampil = items.filter((i) => filter === 'semua' || i.tingkat === filter)
  return (
    <div className="space-y-4">
      <h1 className="text-lg font-bold">Isu & Tindak Lanjut</h1>
      {galat && <div className="pesan-galat">{galat}</div>}
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      {!bolehEdit && (
        <div className="pesan bg-amber-50 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300">
          Status tindak lanjut hanya bisa diubah <b>admin</b> atau <b>analis</b>.
        </div>
      )}
      <div className="kartu">
        <h3 className="kartu-judul">Klaster isu <span className="r">deteksi → tinjau → tugaskan OPD → tangani → selesai</span></h3>
        <div className="flex gap-1.5 flex-wrap mb-3">
          {['semua', 'kritis', 'perhatian', 'pantau'].map((f) => (
            <button key={f} className={filter === f ? 'chip chip-on' : 'chip chip-click'} onClick={() => setFilter(f)}>
              {f === 'semua' ? 'Semua' : f === 'kritis' ? 'Kritis' : f === 'perhatian' ? 'Perlu perhatian' : 'Pantau'}
            </button>
          ))}
        </div>
        <div className="space-y-3">
          {tampil.map((i) => (
            <KartuIsu key={i.topik} isu={i} bolehEdit={bolehEdit} statusSah={statusSah} simpan={simpan} />
          ))}
          {!tampil.length && <div className="muat">Tidak ada klaster isu pada filter ini.</div>}
        </div>
      </div>
    </div>
  )
}

function KartuIsu({ isu, bolehEdit, statusSah, simpan }: {
  isu: ItemIsu; bolehEdit: boolean; statusSah: string[]; simpan: (t: string, f: HTMLFormElement) => Promise<void>
}) {
  const [buka, setBuka] = useState(false)
  const t = isu.tindak
  return (
    <div className="border border-stone-200 dark:border-stone-800 rounded-xl overflow-hidden">
      <button className="w-full text-left p-3 flex items-center gap-3 hover:bg-stone-50 dark:hover:bg-stone-800/50" onClick={() => setBuka(!buka)}>
        <span className={`chip ${isu.tingkat === 'kritis' ? 'bg-rose-100 text-rose-800 dark:bg-rose-900/40 dark:text-rose-300'
          : isu.tingkat === 'perhatian' ? 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300'
          : 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-300'}`}>{isu.tingkat ?? 'selesai/diabaikan'}</span>
        <div className="flex-1 min-w-0">
          <b className="text-sm block truncate">{isu.topik}</b>
          <div className="text-[11px] text-stone-500">{isu.jumlah} berita · {isu.negatif} negatif · {isu.kritis} kritis · OPD: {isu.opd} · terbaru {fmtTanggal(isu.terbaru)}</div>
        </div>
        {t && <span className="chip bg-stone-100 text-stone-600 dark:bg-stone-800 dark:text-stone-300">{t.status}</span>}
        <span className="text-stone-400 text-xs">{buka ? '▲' : '▼'}</span>
      </button>
      {buka && (
        <div className="p-3 pt-0 border-t border-stone-100 dark:border-stone-800 space-y-3">
          {isu.kecamatan.length > 0 && <div className="text-xs text-stone-500">Kecamatan: {isu.kecamatan.map(([k, n]) => `${k} (${n})`).join(' · ')}</div>}
          <details>
            <summary className="text-xs cursor-pointer text-stone-500">Contoh berita ({isu.contoh.length})</summary>
            <div className="mt-2 space-y-2">
              {isu.contoh.map((c, i) => (
                <div key={i} className="text-xs border-l-2 border-stone-200 dark:border-stone-700 pl-2">
                  <a className="font-medium hover:underline" href={c.tautan || '#'} target="_blank" rel="noopener noreferrer">{c.judul}</a>
                  <div className="text-stone-500">{c.media} · {fmtTanggal(c.tanggal)} · <span className={`chip ${KELAS_SENTIMEN[c.sentimen]}`}>{c.sentimen}</span>{c.urgensi ? ` · urgensi ${c.urgensi}` : ''}{c.lokasi ? ` · ${c.lokasi}` : ''}</div>
                  {c.ringkas_ai && <div className="text-stone-400 mt-0.5">{c.ringkas_ai}</div>}
                </div>
              ))}
            </div>
          </details>
          <form className="grid md:grid-cols-4 gap-2 items-end" onSubmit={(e) => { e.preventDefault(); simpan(isu.topik, e.currentTarget) }}>
            <label className="text-xs">Status
              <select name="status" className="inp" defaultValue={t?.status ?? 'baru'} disabled={!bolehEdit}>
                {statusSah.map((s) => <option key={s} value={s}>{s}</option>)}
              </select></label>
            <label className="text-xs">OPD ditugaskan
              <input name="opd_tujuan" className="inp" defaultValue={t?.opd_tujuan ?? isu.opd ?? ''} disabled={!bolehEdit} /></label>
            <label className="text-xs">Tautan bukti
              <input name="bukti_url" className="inp" defaultValue={t?.bukti_url ?? ''} placeholder="https://…" disabled={!bolehEdit} /></label>
            <label className="text-xs md:col-span-4">Catatan tindakan
              <textarea name="catatan" className="inp" rows={2} defaultValue={t?.catatan ?? ''} disabled={!bolehEdit}
                placeholder={t?.status === 'selesai' || t?.status === 'diabaikan' ? 'Wajib saat menutup isu' : 'Ringkasan tindak lanjut…'} /></label>
            {bolehEdit && <button className="btn btn-pri btn-sm md:col-span-4 justify-center">Simpan tindak lanjut</button>}
          </form>
          {t?.riwayat?.length ? (
            <details>
              <summary className="text-xs cursor-pointer text-stone-500">Riwayat ({t.riwayat.length})</summary>
              <div className="mt-1 space-y-1">
                {t.riwayat.map((r, i) => (
                  <div key={i} className="text-[11px] text-stone-500">{fmtWaktu(r.waktu)} — {r.oleh}: {r.status_lama ?? '∅'} → <b>{r.status_baru}</b>{r.catatan ? ` · ${r.catatan}` : ''}</div>
                ))}
              </div>
            </details>
          ) : null}
        </div>
      )}
    </div>
  )
}
