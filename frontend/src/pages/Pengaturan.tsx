import { useCallback, useEffect, useState } from 'react'
import { api, fmtWaktu } from '../api/client'
import type { AuditItem, Kategori, KonfigurasiAI, PengaturanItem, Pengguna, Saya } from '../api/types'
import { useSesi } from '../App'

const PERAN = ['admin', 'analis', 'operator', 'pimpinan', 'opd']

const TAB = [
  { id: 'ai', label: 'Penyedia AI', ket: 'Model bahasa untuk pelabelan otomatis (sentimen, urgensi, topik, lokasi).' },
  { id: 'notif', label: 'Notifikasi', ket: 'Ke mana peringatan penting dikirim: email, Telegram, WhatsApp.' },
  { id: 'akun', label: 'Akun & Keamanan', ket: 'Pengguna dasbor, peran, sandi, dan autentikasi dua faktor.' },
  { id: 'katalog', label: 'Katalog & Sistem', ket: 'Taksonomi isu, ambang operasional, dan jadwal pipeline.' },
  { id: 'audit', label: 'Jejak Audit', ket: 'Catatan perubahan siapa-mengapa, berantai hash (tamper-evident).' },
] as const

type IdTab = (typeof TAB)[number]['id']

export default function Pengaturan() {
  const { saya, bolehUbah } = useSesi()
  const adalahPemilik = saya?.peran === 'pemilik'
  const admin = bolehUbah('pengaturan')
  const tabTersedia = adalahPemilik
    ? TAB
    : TAB.filter((t) => t.id !== 'ai' && t.id !== 'katalog')

  const [tab, setTab] = useState<IdTab>(() => {
    const h = window.location.hash.replace('#', '')
    return (tabTersedia.some((t) => t.id === h) ? h : tabTersedia[0].id) as IdTab
  })

  useEffect(() => {
    if (!tabTersedia.some((t) => t.id === tab)) {
      setTab(tabTersedia[0].id)
      return
    }
    window.location.hash = tab
  }, [tab, tabTersedia])

  const aktif = tabTersedia.find((t) => t.id === tab) ?? tabTersedia[0]

  return (
    <div className="space-y-4">
      <div className="flex items-baseline justify-between flex-wrap gap-2">
        <h1 className="text-lg font-bold">Pengaturan &amp; Audit</h1>
        <span className="text-xs teks-redup">{tabTersedia.length} bagian · pilih tab sesuai kebutuhan</span>
      </div>

      <div className="kartu !p-2">
        <div role="tablist" aria-label="Bagian pengaturan" className="flex gap-1 overflow-x-auto">
          {tabTersedia.map((t) => (
            <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
              className={`btn btn-sm whitespace-nowrap ${tab === t.id ? 'btn-pri' : ''}`}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      <p className="text-xs teks-redup -mt-2">{aktif.ket}</p>

      {tab === 'ai' && adalahPemilik && <PenyediaAI admin={admin} />}
      {tab === 'notif' && <KanalNotifikasi admin={admin} />}
      {tab === 'akun' && (
        <>
          <KartuMFA />
          <GantiSandiSaya />
          {admin && <KelolaPengguna saya={saya} />}
        </>
      )}
      {tab === 'katalog' && adalahPemilik && (
        <>
          {admin && <KategoriAdmin />}
          <PengaturanTabel admin={admin} />
          {admin && <JobPanel />}
        </>
      )}
      {tab === 'audit' && <AuditTabel />}
    </div>
  )
}

interface TotpMulai { rahasia: string; otpauth_uri: string; qr_data_uri: string }

function KartuMFA() {
  const [aktif, setAktif] = useState<boolean | null>(null)
  const [setup, setSetup] = useState<TotpMulai | null>(null)
  const [kode, setKode] = useState('')
  const [pulih, setPulih] = useState('')
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)

  const muat = useCallback(() => {
    api.get<{ aktif: boolean }>('/api/v1/auth/totp').then((j) => setAktif(j.aktif)).catch(() => setAktif(false))
  }, [])
  useEffect(() => { muat() }, [muat])

  async function aktifkan(e: React.FormEvent) {
    e.preventDefault()
    if (!setup) return
    try {
      const j = await api.post<{ kode_pemulihan: string; pesan: string }>('/api/v1/auth/totp/aktifkan',
        { rahasia: setup.rahasia, kode: kode.trim() })
      setPulih(j.kode_pemulihan)
      setSetup(null)
      setKode('')
      setPesan({ ok: true, teks: j.pesan })
      muat()
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  async function nonaktifkan(e: React.FormEvent) {
    e.preventDefault()
    try {
      await api.post('/api/v1/auth/totp/nonaktifkan', { kode: kode.trim() })
      setPesan({ ok: true, teks: 'MFA dimatikan.' })
      setKode('')
      muat()
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  return (
    <div className="kartu">
      <h3 className="kartu-judul">Autentikasi dua faktor (TOTP) <span className="r">
        {aktif == null ? '…' : aktif ? <span className="chip bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300">aktif</span> : 'nonaktif'}
      </span></h3>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      {pulih && (
        <div className="pesan bg-amber-50 text-amber-900 dark:bg-amber-900/20 dark:text-amber-300">
          <b>Kode pemulihan (tampilkan sekali — simpan sekarang):</b>
          <div className="font-mono text-lg tracking-widest my-1 select-all">{pulih}</div>
          Dipakai saat kehilangan authenticator; memakainya mematikan MFA dan Anda mendaftar ulang.
        </div>
      )}
      {aktif === false && !setup && (
        <button className="btn btn-pri" onClick={async () => { try { setSetup(await api.post<TotpMulai>('/api/v1/auth/totp/mulai')) } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) } }}>
          Aktifkan MFA
        </button>
      )}
      {setup && (
        <div className="grid md:grid-cols-2 gap-4 items-start">
          <div>
            <p className="text-sm">1. Pindai QR dengan aplikasi authenticator (Google Authenticator, Authy, dll.):</p>
            <img src={setup.qr_data_uri} alt="QR MFA" className="w-44 h-44 mt-2 rounded-lg border border-stone-200 bg-white p-1" />
            <p className="text-[11px] text-stone-400 mt-1 break-all">atau masukkan kunci manual: <code className="font-mono">{setup.rahasia}</code></p>
          </div>
          <form onSubmit={aktifkan}>
            <p className="text-sm">2. Masukkan 6 digit kode yang tampil di aplikasi:</p>
            <input className="inp tracking-widest text-center mt-2" value={kode} onChange={(e) => setKode(e.target.value)}
              inputMode="numeric" maxLength={6} placeholder="123456" />
            <div className="flex gap-2 mt-3">
              <button className="btn btn-pri">Aktifkan</button>
              <button type="button" className="btn" onClick={() => { setSetup(null); setKode('') }}>Batal</button>
            </div>
          </form>
        </div>
      )}
      {aktif === true && (
        <form className="flex gap-2 items-end max-w-md" onSubmit={nonaktifkan}>
          <label className="flex-1"><span className="label">Kode TOTP saat ini (untuk mematikan)</span>
            <input className="inp tracking-widest" value={kode} onChange={(e) => setKode(e.target.value)}
              inputMode="numeric" maxLength={32} placeholder="6 digit" /></label>
          <button className="btn">Matikan MFA</button>
        </form>
      )}
      <p className="text-[11px] text-stone-400 mt-2">
        Lapisan kedua di atas sandi: saat masuk Anda diminta kode berjalan 6 digit dari aplikasi authenticator. Sangat disarankan untuk akun admin.
      </p>
    </div>
  )
}

function KanalNotifikasi({ admin }: { admin: boolean }) {
  const [k, setK] = useState<Record<string, string>>({})
  const [aktif, setAktif] = useState<Record<string, boolean>>({})
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  useEffect(() => { api.get<never>('/api/v1/notifikasi').then((j: never) => { const d = j as Record<string, unknown>; setK({ email: d.email as string, telegram: d.telegram as string, wa: d.wa as string, koran_telegram: d.koran_telegram as string }); setAktif(d.kanal_aktif as Record<string, boolean>) }).catch(() => {}) }, [])
  async function simpan(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    try {
      await api.post('/api/v1/notifikasi', Object.fromEntries(f))
      setPesan({ ok: true, teks: 'Kanal notifikasi tersimpan.' })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }
  return (
    <div className="kartu">
      <h3 className="kartu-judul">Kanal pengiriman peringatan <span className="r">
        email {aktif.email ? 'aktif' : 'belum diatur'} · telegram {aktif.telegram ? 'aktif' : 'belum'} · wa {aktif.wa ? 'aktif' : 'belum'}
      </span></h3>
      <form className="grid md:grid-cols-2 gap-3" onSubmit={simpan}>
        {([['email', 'Email (pisahkan dengan koma, maks 10)'], ['telegram', 'Telegram chat ID'], ['wa', 'WhatsApp (format internasional)'], ['koran_telegram', 'Telegram penerima Kabar Pagi']] as const).map(([medan, label]) => (
          <label key={medan} className={medan === 'email' ? 'md:col-span-2' : ''}>
            <span className="label">{label}</span>
            <input name={medan} className="inp" defaultValue={k[medan] ?? ''} disabled={!admin} />
          </label>
        ))}
        {admin && <div className="md:col-span-2"><button className="btn btn-pri">Simpan kanal</button></div>}
      </form>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      {!admin && <div className="text-xs text-stone-400 mt-2">Hanya admin yang dapat mengubah tujuan kanal.</div>}
    </div>
  )
}

function KelolaPengguna({ saya }: { saya: Saya | null }) {
  const [items, setItems] = useState<Pengguna[]>([])
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const muat = useCallback(() => {
    api.get<{ pengguna: Pengguna[] }>('/api/v1/auth/pengguna').then((j) => setItems(j.pengguna)).catch((e) => setPesan({ ok: false, teks: (e as Error).message }))
  }, [])
  useEffect(() => { muat() }, [muat])
  async function aksi(badan: Record<string, unknown>, sukses: string) {
    try {
      await api.post('/api/v1/auth/pengguna', badan)
      setPesan({ ok: true, teks: sukses })
      muat()
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }
  return (
    <div className="kartu">
      <h3 className="kartu-judul">Pengguna dasbor <span className="r">{items.length}</span></h3>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      <div className="tblwrap"><table className="tabel">
        <thead><tr><th>Pengguna</th><th>Peran</th><th>Status</th><th>Terakhir masuk</th><th></th></tr></thead>
        <tbody>{items.map((p) => (
          <tr key={p.id}>
            <td className="font-medium">{p.nama_tampil || p.nama_pengguna}<div className="text-xs text-stone-400">{p.nama_pengguna}</div></td>
            <td>
              <select className="inp !py-1 !text-xs max-w-32" value={p.peran} disabled={p.id === saya?.nama?.length}
                onChange={(e) => aksi({ aksi: 'ubah', id: p.id, peran: e.target.value }, `Peran ${p.nama_pengguna} diubah.`)}>
                {PERAN.map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </td>
            <td>{p.aktif ? <span className="chip bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300">aktif</span> : <span className="chip bg-stone-200 dark:bg-stone-700">nonaktif</span>}{p.terkunci_sampai && <div className="text-[11px] text-rose-500">terkunci s/d {fmtWaktu(p.terkunci_sampai)}</div>}</td>
            <td className="text-xs whitespace-nowrap">{fmtWaktu(p.terakhir_masuk)}</td>
            <td className="flex gap-1">
              <button className="btn btn-sm" onClick={() => { const s = prompt(`Sandi baru untuk ${p.nama_pengguna} (≥12, besar+kecil+angka):`); if (s) aksi({ aksi: 'sandi', id: p.id, sandi: s }, `Sandi ${p.nama_pengguna} diatur ulang.`) }}>Atur sandi</button>
              <button className="btn btn-sm" onClick={() => aksi({ aksi: 'ubah', id: p.id, aktif: !p.aktif }, p.aktif ? 'Pengguna dinonaktifkan.' : 'Pengguna diaktifkan.')}>{p.aktif ? 'Nonaktifkan' : 'Aktifkan'}</button>
            </td>
          </tr>
        ))}</tbody>
      </table></div>
      <details className="mt-3">
        <summary className="text-sm cursor-pointer font-medium">Tambah pengguna baru</summary>
        <form className="grid md:grid-cols-4 gap-2 items-end mt-2" onSubmit={(e) => {
          e.preventDefault()
          const f = new FormData(e.currentTarget)
          aksi({ aksi: 'tambah', nama_pengguna: f.get('nama_pengguna'), nama_tampil: f.get('nama_tampil'), peran: f.get('peran'), sandi: f.get('sandi') },
            `Pengguna ${f.get('nama_pengguna')} ditambahkan.`)
          e.currentTarget.reset()
        }}>
          <label><span className="label">Nama pengguna</span><input name="nama_pengguna" className="inp" required pattern="[a-z0-9][a-z0-9._-]{2,31}" /></label>
          <label><span className="label">Nama tampil</span><input name="nama_tampil" className="inp" maxLength={60} /></label>
          <label><span className="label">Peran</span><select name="peran" className="inp">{PERAN.map((r) => <option key={r}>{r}</option>)}</select></label>
          <label><span className="label">Sandi awal</span><input name="sandi" type="password" className="inp" required minLength={12} placeholder="≥12, besar+kecil+angka" /></label>
          <div className="md:col-span-4"><button className="btn btn-pri">Tambah pengguna</button></div>
        </form>
      </details>
    </div>
  )
}

function GantiSandiSaya() {
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  return (
    <div className="kartu">
      <h3 className="kartu-judul">Ganti sandi saya</h3>
      <form className="grid md:grid-cols-3 gap-2 items-end max-w-2xl" onSubmit={async (e) => {
        e.preventDefault()
        const f = new FormData(e.currentTarget)
        try {
          await api.post('/api/v1/auth/sandi', { sandi_lama: f.get('lama'), sandi_baru: f.get('baru') })
          setPesan({ ok: true, teks: 'Sandi diganti; sesi perangkat lain diakhiri.' })
          e.currentTarget.reset()
        } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
      }}>
        <label><span className="label">Sandi lama</span><input name="lama" type="password" className="inp" required autoComplete="current-password" /></label>
        <label><span className="label">Sandi baru</span><input name="baru" type="password" className="inp" required minLength={12} autoComplete="new-password" placeholder="≥12, besar+kecil+angka" /></label>
        <div><button className="btn btn-pri">Ganti sandi</button></div>
      </form>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
    </div>
  )
}

function KategoriAdmin() {
  const [items, setItems] = useState<Kategori[]>([])
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const muat = useCallback(() => { api.get<{ items: Kategori[] }>('/api/v1/admin/kategori').then((j) => setItems(j.items)).catch(() => {}) }, [])
  useEffect(() => { muat() }, [muat])
  async function simpan(e: React.FormEvent<HTMLFormElement>, id?: number) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    try {
      await api.post('/api/v1/admin/kategori', {
        id, topik: f.get('topik'), opd: f.get('opd'), sla_jam: Number(f.get('sla_jam')) || 48,
        pola: f.get('pola'), aktif: f.get('aktif') === '1',
      })
      setPesan({ ok: true, teks: 'Kategori tersimpan — terapkan ke arsip lewat job "klasifikasi-ulang".' })
      muat()
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }
  return (
    <div className="kartu">
      <h3 className="kartu-judul">Taksonomi isu & penanggung jawab OPD <span className="r">{items.length} kategori</span></h3>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      <div className="space-y-2">
        {items.map((k) => (
          <form key={k.id} className="grid md:grid-cols-12 gap-2 items-end border-b border-stone-100 dark:border-stone-800 pb-2" onSubmit={(e) => simpan(e, k.id)}>
            <label className="md:col-span-2"><span className="label">Topik</span><input name="topik" className="inp" defaultValue={k.topik} /></label>
            <label className="md:col-span-2"><span className="label">OPD</span><input name="opd" className="inp" defaultValue={k.opd} /></label>
            <label className="md:col-span-1"><span className="label">SLA</span><input name="sla_jam" type="number" className="inp" defaultValue={k.sla_jam} min={1} max={8760} /></label>
            <label className="md:col-span-5"><span className="label">Pola kata (regex)</span><textarea name="pola" className="inp font-mono !text-xs" rows={2} defaultValue={k.pola} /></label>
            <label className="md:col-span-1"><span className="label">Status</span><select name="aktif" className="inp" defaultValue={k.aktif ? '1' : '0'}><option value="1">aktif</option><option value="0">nonaktif</option></select></label>
            <div className="md:col-span-1 flex gap-1"><button className="btn btn-sm btn-pri">Simpan</button></div>
          </form>
        ))}
      </div>
      <details className="mt-3">
        <summary className="text-sm cursor-pointer font-medium">Tambah kategori baru</summary>
        <form className="grid md:grid-cols-6 gap-2 items-end mt-2" onSubmit={(e) => simpan(e)}>
          <label><span className="label">Topik</span><input name="topik" className="inp" required /></label>
          <label><span className="label">OPD</span><input name="opd" className="inp" required /></label>
          <label><span className="label">SLA jam</span><input name="sla_jam" type="number" className="inp" defaultValue={72} /></label>
          <label className="md:col-span-2"><span className="label">Pola kata (regex)</span><input name="pola" className="inp font-mono" required placeholder="\\b(kata a|kata b)\\b" /></label>
          <input type="hidden" name="aktif" value="1" />
          <div><button className="btn btn-pri">Tambah</button></div>
        </form>
      </details>
    </div>
  )
}

function PengaturanTabel({ admin }: { admin: boolean }) {
  const [items, setItems] = useState<PengaturanItem[]>([])
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [kat, setKat] = useState('semua')
  const [cari, setCari] = useState('')
  useEffect(() => { api.get<{ items: PengaturanItem[] }>('/api/v1/admin/pengaturan').then((j) => setItems(j.items)).catch(() => {}) }, [])
  const kategori = Array.from(new Set(items.map((i) => i.kategori)))
  const q = cari.trim().toLowerCase()
  const tampil = items
    .filter((i) => kat === 'semua' || i.kategori === kat)
    .filter((i) => !q || `${i.kunci} ${i.catatan} ${i.kategori}`.toLowerCase().includes(q))
  return (
    <div className="kartu">
      <h3 className="kartu-judul">Parameter operasional <span className="r">berlaku pada pipeline berikutnya</span></h3>
      <div className="flex gap-1.5 flex-wrap items-center mb-3">
        <input className="inp max-w-56 !py-1 !text-xs" placeholder="Cari parameter…" value={cari}
          onChange={(e) => setCari(e.target.value)} aria-label="Cari parameter" />
        <button className={kat === 'semua' ? 'chip chip-on' : 'chip chip-click'} onClick={() => setKat('semua')}>semua</button>
        {kategori.map((k) => <button key={k} className={kat === k ? 'chip chip-on' : 'chip chip-click'} onClick={() => setKat(k)}>{k}</button>)}
      </div>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      <div className="tblwrap"><table className="tabel">
        <thead><tr><th>Parameter</th><th className="text-right">Nilai</th><th>Keterangan</th><th>Diubah</th><th></th></tr></thead>
        <tbody>{tampil.map((p) => (
          <tr key={p.kunci}>
            <td className="font-mono text-xs">{p.kunci}<div className="text-stone-400 font-sans">{p.kategori}</div></td>
            <td className="text-right">
              {admin ? (
                <input className="inp !py-1 !text-xs text-right max-w-44" defaultValue={p.nilai}
                  onBlur={async (e) => {
                    if (e.target.value === p.nilai) return
                    try {
                      await api.post('/api/v1/admin/pengaturan', { kunci: p.kunci, nilai: e.target.value })
                      setPesan({ ok: true, teks: `${p.kunci} diperbarui.` })
                    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }); e.target.value = p.nilai }
                  }} />
              ) : <b className="tabular-nums">{p.nilai}</b>}
            </td>
            <td className="text-xs text-stone-500">{p.catatan}</td>
            <td className="text-xs whitespace-nowrap text-stone-400">{fmtWaktu(p.diperbarui)}</td>
            <td></td>
          </tr>
        ))}</tbody>
      </table></div>
      {!tampil.length && <div className="muat">Tidak ada parameter yang cocok.</div>}
    </div>
  )
}

function JobPanel() {
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [jalan, setJalan] = useState(false)
  async function jalankan(job: string, opsi: Record<string, unknown> = {}) {
    setJalan(true)
    try {
      await api.post('/api/v1/admin/job', { job, llm: true, ...opsi })
      setPesan({ ok: true, teks: `Job "${job}" berjalan di latar — lihat status di bawah.` })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) } finally { setJalan(false) }
  }
  return (
    <div className="kartu">
      <h3 className="kartu-judul">Jalankan job sekarang <span className="r">satu job pada satu waktu</span></h3>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      <div className="flex gap-2 flex-wrap">
        <button className="btn btn-pri" disabled={jalan} onClick={() => jalankan('pipeline')}>▶ Pipeline berita</button>
        <button className="btn" disabled={jalan} onClick={() => jalankan('klasifikasi-ulang')}>Klasifikasi ulang arsip</button>
        <button className="btn" disabled={jalan} onClick={() => jalankan('sosmed')}>Tarik sosmed</button>
        <button className="btn" disabled={jalan} onClick={() => jalankan('youtube')}>YouTube</button>
        <button className="btn" disabled={jalan} onClick={() => jalankan('lembar')}>Impor lembar</button>
        <button className="btn" disabled={jalan} onClick={() => jalankan('koran')}>Kabar Pagi</button>
        <button className="btn" disabled={jalan} onClick={() => jalankan('cadangan')}>Cadangan DB</button>
        <button className="btn" disabled={jalan} onClick={() => jalankan('agen')}>Agen peringatan</button>
      </div>
    </div>
  )
}

function AuditTabel() {
  const [items, setItems] = useState<AuditItem[]>([])
  const [rantai, setRantai] = useState<boolean | null>(null)
  useEffect(() => {
    api.get<{ items: AuditItem[]; rantai_sah: boolean }>('/api/v1/admin/audit')
      .then((j) => { setItems(j.items); setRantai(j.rantai_sah) }).catch(() => {})
  }, [])
  return (
    <div className="kartu">
      <h3 className="kartu-judul">Jejak audit <span className="r">{items.length} terakhir · append-only</span>
        {rantai != null && (
          <span className={`chip ml-2 ${rantai ? 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300'
            : 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300'}`}>
            {rantai ? 'rantai hash sah' : 'RANTAI TERGANGU'}
          </span>
        )}
      </h3>
      <div className="tblwrap"><table className="tabel">
        <thead><tr><th>Waktu</th><th>Pelaku</th><th>Aksi</th><th>Objek</th><th>Nilai</th><th>IP</th></tr></thead>
        <tbody>{items.map((a, i) => (
          <tr key={i}>
            <td className="text-xs whitespace-nowrap text-stone-400">{fmtWaktu(a.waktu)}</td>
            <td className="text-xs font-medium">{a.aktor}</td>
            <td className="text-xs"><span className="chip bg-stone-100 dark:bg-stone-800">{a.aksi}</span></td>
            <td className="text-xs max-w-48 truncate">{a.entitas}</td>
            <td className="text-xs max-w-56 truncate text-stone-500">{a.nilai_lama ?? '∅'} → {a.nilai_baru ?? '∅'}</td>
            <td className="text-xs text-stone-400">{a.ip}</td>
          </tr>
        ))}</tbody>
      </table></div>
      {!items.length && <div className="muat">Belum ada jejak audit.</div>}
    </div>
  )
}


/** Penyedia AI (LLM) — diisi tim yang menyewakan; kunci disimpan terenkripsi. */
function PenyediaAI({ admin }: { admin: boolean }) {
  const [k, setK] = useState<KonfigurasiAI | null>(null)
  const [url, setUrl] = useState('')
  const [model, setModel] = useState('')
  const [kunci, setKunci] = useState('')
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [sibuk, setSibuk] = useState<'simpan' | 'uji' | null>(null)

  const muat = useCallback(() => {
    api.get<KonfigurasiAI>('/api/v1/admin/ai').then((j) => {
      setK(j); setUrl(j.url); setModel(j.model)
    }).catch(() => {})
  }, [])
  useEffect(() => { muat() }, [muat])

  async function uji() {
    setPesan(null); setSibuk('uji')
    try {
      const j = await api.post<{ ok: boolean; pesan: string }>('/api/v1/admin/ai/uji',
        { url, model, kunci: kunci || undefined })
      setPesan({ ok: j.ok, teks: j.pesan })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
    finally { setSibuk(null) }
  }

  async function simpan(e: React.FormEvent) {
    e.preventDefault(); setPesan(null); setSibuk('simpan')
    try {
      const j = await api.post<KonfigurasiAI>('/api/v1/admin/ai', { url, model, kunci })
      setK(j); setKunci('')
      setPesan({ ok: true, teks: 'Penyedia AI tersimpan. Pipeline berikutnya memakai konfigurasi ini.' })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
    finally { setSibuk(null) }
  }

  async function hapusKunci() {
    if (!window.confirm('Hapus kunci API? Pelabelan AI berhenti sampai kunci diisi lagi.')) return
    try { setK(await api.delete<KonfigurasiAI>('/api/v1/admin/ai/kunci')); setPesan({ ok: true, teks: 'Kunci dihapus.' }) }
    catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  const warna = k?.siap ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200'
    : 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200'

  return (
    <div className="kartu">
      <h3 className="kartu-judul">Penyedia AI <span className="r">
        {k ? (k.siap ? `aktif · ${k.model} · dari ${k.sumber}` : 'belum siap — pelabelan AI mati, leksikon tetap jalan') : 'memuat…'}
      </span></h3>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      {k && (
        <div className="flex flex-wrap items-center gap-2 mb-3 text-xs">
          <span className={`chip ${warna}`}>{k.siap ? 'siap' : 'tidak siap'}</span>
          <span className="chip">kunci: {k.kunci_ada ? k.kunci_samar : 'belum diisi'}</span>
          <span className="text-stone-500">Kunci disimpan terenkripsi; tidak pernah dikirim balik ke peramban.</span>
        </div>
      )}
      {admin ? (
        <form onSubmit={simpan} className="grid md:grid-cols-12 gap-2 items-end">
          <label className="md:col-span-5"><span className="label">Alamat API (OpenAI-compatible)</span>
            <input className="inp" value={url} onChange={(e) => setUrl(e.target.value)} required
              placeholder="https://api.deepseek.com/chat/completions" /></label>
          <label className="md:col-span-3"><span className="label">Model</span>
            <input className="inp" value={model} onChange={(e) => setModel(e.target.value)} required
              placeholder="deepseek-chat" /></label>
          <label className="md:col-span-2"><span className="label">Kunci API</span>
            <input className="inp" type="password" value={kunci} onChange={(e) => setKunci(e.target.value)}
              placeholder={k?.kunci_ada ? 'biarkan kosong = tetap' : 'sk-…'} autoComplete="off" /></label>
          <div className="md:col-span-2 flex gap-1">
            <button className="btn btn-sm btn-pri" disabled={sibuk !== null}>{sibuk === 'simpan' ? '…' : 'Simpan'}</button>
            <button type="button" className="btn btn-sm" onClick={uji} disabled={sibuk !== null}>{sibuk === 'uji' ? '…' : 'Uji'}</button>
            {k?.kunci_ada && <button type="button" className="btn btn-sm" onClick={hapusKunci}>Hapus</button>}
          </div>
        </form>
      ) : (
        <div className="pesan bg-amber-50 text-amber-800 dark:bg-amber-900/30 dark:text-amber-300">
          Hanya admin yang dapat mengubah penyedia AI.
        </div>
      )}
    </div>
  )
}
