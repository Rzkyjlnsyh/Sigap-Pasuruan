import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity, Building2, CheckCircle2, Cpu, Database, Eye, EyeOff, Filter, KeyRound,
  LogOut, Menu, Moon, Play, Plus, RefreshCw, Search, Server, Settings2, ShieldAlert,
  ShieldCheck, Sun, Users, X,
} from 'lucide-react'
import { api, fmtAngka, fmtWaktu, GalatAPI } from '../api/client'
import { useSesi } from '../App'
import { gantiTemaBertetes } from '../lib/tema'
import { BiayaAiPanel } from './BiayaAiPanel'
import { JadwalCronPanel } from './JadwalCronPanel'

type MenuId = 'ringkasan' | 'klien' | 'moderasi' | 'ai' | 'sistem'

const MENU_KONSOL: { id: MenuId; label: string; ikon: typeof Activity }[] = [
  { id: 'ringkasan', label: 'Ringkasan & Mesin', ikon: Activity },
  { id: 'klien', label: 'Klien & Lisensi', ikon: Building2 },
  { id: 'moderasi', label: 'Moderasi Pantauan', ikon: Filter },
  { id: 'ai', label: 'AI & Integrasi', ikon: Cpu },
  { id: 'sistem', label: 'Jadwal & Audit', ikon: Settings2 },
]

export default function ConsoleApp({ gelap, setGelap }: { gelap: boolean; setGelap: () => void }) {
  const { saya, muat, masuk, keluar } = useSesi()
  const [menu, setMenu] = useState<MenuId>('ringkasan')
  const [drawerBuka, setDrawerBuka] = useState(false)
  const [tergulir, setTergulir] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    setDrawerBuka(false)
    setTergulir(false)
    scrollRef.current?.scrollTo({ top: 0 })
  }, [menu])

  useEffect(() => {
    if (!drawerBuka) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setDrawerBuka(false) }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [drawerBuka])

  if (muat) return <div className="muat">Memeriksa sesi pengelola…</div>
  if (!saya || saya.peran !== 'pemilik') {
    return <LoginKonsol gelap={gelap} setGelap={setGelap} masuk={masuk} peranSalah={Boolean(saya && saya.peran !== 'pemilik')} keluar={keluar} />
  }

  const aktif = MENU_KONSOL.find((m) => m.id === menu)!

  const renderNav = () => (
    <nav className="sk-nav flex-1 min-h-0 overflow-y-auto py-1 space-y-1">
      <div className="sk-sec uppercase">Konsol Pengelola</div>
      {MENU_KONSOL.map((m) => {
        const on = menu === m.id
        return (
          <button
            key={m.id}
            type="button"
            onClick={() => setMenu(m.id)}
            className={`sk-link w-full flex items-center gap-2.5 px-3 text-sm text-left ${
              on ? 'bg-[var(--sk-ink)] text-[var(--sk-ink-fg)] font-semibold' : ''
            }`}
          >
            <m.ikon className="w-4 h-4 shrink-0 opacity-85" aria-hidden />
            <span className="flex-1 truncate">{m.label}</span>
          </button>
        )
      })}
    </nav>
  )

  return (
    <div className="sk-shell">
      <aside className="sk-rail hidden lg:flex flex-col w-60 shrink-0 h-full" aria-label="Navigasi konsol">
        <div className="flex items-center gap-2.5 px-2 pb-3 mb-1 border-b border-[var(--sk-line)]">
          <div className="w-9 h-9 rounded-xl bg-sigap-600 text-white grid place-items-center shrink-0">
            <Server className="w-5 h-5" aria-hidden />
          </div>
          <div className="leading-tight min-w-0">
            <b className="text-sm block truncate">SIGAP AGENT</b>
            <div className="text-[11px] teks-redup truncate">Konsol Mesin Multi-Tenant</div>
          </div>
        </div>
        {renderNav()}
        <div className="border-t border-[var(--sk-line)] pt-3 mt-2 px-1 flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-full bg-sigap-600 text-white grid place-items-center text-xs font-bold shrink-0">
            PM
          </div>
          <div className="flex-1 min-w-0 leading-tight">
            <b className="text-xs block truncate">{saya.nama}</b>
            <span className="text-[11px] teks-redup block truncate">Pemilik Mesin</span>
          </div>
          <button type="button" className="sk-tool-btn" onClick={keluar} title="Keluar" aria-label="Keluar">
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </aside>

      {drawerBuka && <div className="sk-backdrop lg:hidden" onClick={() => setDrawerBuka(false)} aria-hidden />}
      <aside className={`sk-rail sk-rail-drawer lg:hidden ${drawerBuka ? 'terbuka' : ''}`} aria-label="Menu konsol seluler">
        <div className="flex items-center justify-between gap-2 px-2 pb-3 mb-1 border-b border-[var(--sk-line)]">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-sigap-600 text-white grid place-items-center">
              <Server className="w-4 h-4" />
            </div>
            <b className="text-sm">SIGAP AGENT</b>
          </div>
          <button type="button" className="sk-tool-btn" onClick={() => setDrawerBuka(false)} aria-label="Tutup menu">
            <X className="w-4 h-4" />
          </button>
        </div>
        {renderNav()}
      </aside>

      <div className="sk-stage">
        <header className={`sk-top ${tergulir ? 'tergulir' : ''}`}>
          <div className="sk-topbar flex items-center justify-between px-3 py-2.5 lg:px-5 lg:py-3">
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                className="sk-tool-btn lg:hidden border border-[var(--sk-line)] bg-[var(--sk-card)]"
                onClick={() => setDrawerBuka(true)}
                aria-label="Buka menu konsol"
              >
                <Menu className="w-4 h-4" />
              </button>
              <span className="sk-topbar-title truncate">{aktif.label}</span>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <span className="hidden md:inline-flex items-center gap-1.5 chip bg-emerald-100 text-emerald-900 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-200 dark:border-emerald-800">
                <ShieldCheck className="w-3.5 h-3.5" aria-hidden />
                Mode Pemilik
              </span>
              <div className="sk-tools">
                <button
                  type="button"
                  className="sk-tool-btn"
                  onClick={(e) => gantiTemaBertetes(e.currentTarget, setGelap)}
                  title={gelap ? 'Mode terang' : 'Mode gelap'}
                  aria-label="Ganti tema"
                >
                  {gelap ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
                </button>
                <button type="button" className="sk-tool-btn" onClick={keluar} aria-label="Keluar">
                  <LogOut className="w-4 h-4" />
                  <span className="hidden md:inline">Keluar</span>
                </button>
              </div>
            </div>
          </div>
        </header>

        <div ref={scrollRef} className="sk-scroll" onScroll={(e) => setTergulir(e.currentTarget.scrollTop > 4)}>
          <main className="sk-view p-4 lg:p-6 max-w-[1500px] w-full mx-auto">
            {menu === 'ringkasan' && <RingkasanMesin />}
            {menu === 'klien' && <KlienPanel />}
            {menu === 'moderasi' && <ModerasiPanel />}
            {menu === 'ai' && <div className="space-y-4"><AiPanel /><MetaPanel /><BiayaAiPanel /></div>}
            {menu === 'sistem' && <SistemAuditPanel />}
          </main>
        </div>
      </div>
    </div>
  )
}

function LoginKonsol({
  gelap, setGelap, masuk, peranSalah, keluar,
}: {
  gelap: boolean
  setGelap: () => void
  masuk: (u: string, p: string, totp?: string) => Promise<void>
  peranSalah: boolean
  keluar: () => Promise<void>
}) {
  const [u, setU] = useState('')
  const [p, setP] = useState('')
  const [totp, setTotp] = useState('')
  const [perluTotp, setPerluTotp] = useState(false)
  const [lihat, setLihat] = useState(false)
  const [galat, setGalat] = useState('')
  const [jalan, setJalan] = useState(false)

  async function kirim(e: React.FormEvent) {
    e.preventDefault()
    setGalat('')
    setJalan(true)
    try {
      await masuk(u.trim(), p, totp.trim() || undefined)
    } catch (err) {
      const msg = err instanceof GalatAPI ? err.message : 'Gagal masuk.'
      if (msg.includes('TOTP')) setPerluTotp(true)
      setGalat(msg)
    } finally {
      setJalan(false)
    }
  }

  return (
    <div className="min-h-screen grid place-items-center p-6" style={{ background: 'var(--sk-bg)' }}>
      <button
        type="button"
        onClick={setGelap}
        className="btn btn-sm fixed top-4 right-4"
        aria-label="Ganti tema"
      >
        {gelap ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
      </button>
      <form onSubmit={kirim} className="sk-gcard">
        <div className="w-14 h-14 rounded-2xl bg-sigap-600 text-white grid place-items-center mx-auto mb-3 shadow-lg">
          <Server className="w-7 h-7" aria-hidden />
        </div>
        <div className="sk-gkicker">Konsol Pengelola Mesin</div>
        <h1 className="sk-gjudul">SIGAP <em>Agent</em></h1>
        <p className="sk-ghead">
          Kelola penyedia AI (DeepSeek), mesin crawler multi-tenant, lisensi klien, dan moderasi pantauan.
        </p>

        {peranSalah && (
          <div className="pesan-galat mb-3">
            Sesi aktif Anda adalah akun klien, bukan pemilik mesin.{' '}
            <button type="button" className="underline font-semibold" onClick={keluar}>Keluar dulu</button>
          </div>
        )}

        <label className="label" htmlFor="ku">Nama pengguna pemilik</label>
        <input id="ku" className="inp" value={u} onChange={(e) => setU(e.target.value)} autoComplete="username" required autoFocus />

        <label className="label mt-3" htmlFor="kp">Kata sandi</label>
        <div className="relative">
          <input
            id="kp"
            type={lihat ? 'text' : 'password'}
            className="inp pr-12"
            value={p}
            onChange={(e) => setP(e.target.value)}
            autoComplete="current-password"
            required
          />
          <button
            type="button"
            className="absolute right-2 top-1/2 -translate-y-1/2 sk-tool-btn"
            onClick={() => setLihat((v) => !v)}
            aria-label={lihat ? 'Sembunyikan sandi' : 'Tampilkan sandi'}
          >
            {lihat ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
          </button>
        </div>

        {perluTotp && (
          <>
            <label className="label mt-3" htmlFor="kt">Kode autentikator (TOTP)</label>
            <input id="kt" className="inp tracking-widest text-center" value={totp} onChange={(e) => setTotp(e.target.value)} inputMode="numeric" />
          </>
        )}
        {galat && <div className="pesan-galat mt-3">{galat}</div>}
        <button type="submit" className="btn btn-pri w-full justify-center mt-5 py-2.5" disabled={jalan}>
          {jalan ? 'Memverifikasi…' : 'Masuk ke Konsol Pengelola'}
        </button>
      </form>
    </div>
  )
}

/* ================================================================ 1. Ringkasan & Mesin */
interface RingkasanRes {
  klien_total: number; klien_aktif: number; pengguna_total: number; artikel_total: number; berlabel_ai: number
  kata_kunci_aktif: number; kata_kunci_dikecualikan: number
  situs_opd_aktif: number; situs_opd_dikecualikan: number
  sumber_aktif: number; sumber_dikecualikan: number
  ai_provider: { url: string; model: string; siap: boolean; sumber: string; kunci_samar: string }
  ai: { panggilan: number; token_masuk: number; token_keluar: number; biaya_total: number; biaya_hari_ini: number }
  cadangan: { waktu: string; status: string; ukuran: number; artikel: number } | null
  run_terakhir: { id: number; mulai: string; selesai: string | null; sumber: string; status: string; jumlah_masuk: number; jumlah_diterima: number; jumlah_gagal: number; pesan: string | null }[]
  job: { nama: string | null; mulai: string | null; selesai: string | null; kode: number | null }
}

function RingkasanMesin() {
  const [r, setR] = useState<RingkasanRes | null>(null)
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)

  const muat = useCallback(() => {
    api.get<RingkasanRes>('/api/v1/pemilik/ringkasan').then(setR).catch((e) => setPesan({ ok: false, teks: (e as Error).message }))
  }, [])
  useEffect(() => { muat() }, [muat])

  async function jalanJob(job: string) {
    setPesan(null)
    try {
      const res = await api.post<{ pesan: string }>('/api/v1/admin/job', { job, llm: true })
      setPesan({ ok: true, teks: res.pesan })
      muat()
    } catch (e) {
      setPesan({ ok: false, teks: (e as Error).message })
    }
  }

  if (!r) return <div className="muat">Memuat ringkasan mesin…</div>

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
<div className="kartu">
          <div className="kpi-l">Tenant aktif</div>
          <div className="kpi-v mt-1">{r.klien_aktif}/{r.klien_total}</div>
          <div className="text-[11px] teks-redup mt-1">{r.pengguna_total} pengguna terdaftar</div>
        </div>
<div className="kartu">
          <div className="kpi-l">Total artikel</div>
          <div className="kpi-v mt-1">{fmtAngka(r.artikel_total)}</div>
          <div className="text-[11px] teks-redup mt-1">{fmtAngka(r.berlabel_ai)} berlabel AI</div>
        </div>
<div className="kartu">
          <div className="kpi-l">Pantauan aktif</div>
          <div className="kpi-v mt-1">{fmtAngka(r.kata_kunci_aktif + r.situs_opd_aktif + r.sumber_aktif)}</div>
          <div className="text-[11px] teks-redup mt-1">
            {r.kata_kunci_dikecualikan + r.situs_opd_dikecualikan + r.sumber_dikecualikan} dikecualikan
          </div>
        </div>
<div className="kartu">
          <div className="kpi-l">Penyedia AI</div>
          <div className={`kpi-v mt-1 ${r.ai_provider.siap ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-600 dark:text-amber-400'}`}>
            {r.ai_provider.siap ? 'Siap' : 'Belum diisi'}
          </div>
          <div className="text-[11px] teks-redup mt-1 truncate">{r.ai_provider.model}</div>
        </div>
<div className="kartu">
          <div className="kpi-l">Biaya AI hari ini</div>
          <div className="kpi-v mt-1">Rp{fmtAngka(Math.round(r.ai.biaya_hari_ini))}</div>
          <div className="text-[11px] teks-redup mt-1">Total Rp{fmtAngka(Math.round(r.ai.biaya_total))}</div>
        </div>
      </div>

      <div className="grid lg:grid-cols-2 gap-3">
        <div className="kartu space-y-3">
          <div className="kartu-judul !mb-0">
            <span>Kontrol mesin crawler &amp; job</span>
            <button type="button" className="btn btn-sm" onClick={muat}>
              <RefreshCw className="w-3.5 h-3.5" aria-hidden /> Segarkan
            </button>
          </div>
          {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
          <div className="flex flex-wrap gap-2">
            {[
              ['pipeline', 'Pipeline Berita'],
              ['muse', 'Tarik TikTok (Muse)'],
              ['youtube', 'Tarik YouTube (Video & Shorts)'],
              ['meta', 'Tarik Meta (IG/FB)'],
              ['laporan', 'Buat Laporan PDF'],
              ['cadangan', 'Backup PostgreSQL'],
              ['klasifikasi-ulang', 'Klasifikasi Ulang AI'],
            ].map(([kode, label]) => (
              <button key={kode} type="button" className="btn btn-sm" onClick={() => jalanJob(kode)}>
                <Play className="w-3.5 h-3.5" aria-hidden /> {label}
              </button>
            ))}
          </div>
          <div className="text-xs teks-redup">
            Job terakhir: <b>{r.job.nama ?? 'belum ada'}</b>
            {r.job.mulai ? ` · mulai ${r.job.mulai}` : ''}
            {r.job.kode != null ? ` · kode ${r.job.kode}` : r.job.nama ? ' · sedang berjalan' : ''}
          </div>
        </div>

        <div className="kartu space-y-2">
          <div className="kartu-judul !mb-0">
            <span>Cadangan basis data</span>
            <Database className="w-4 h-4 teks-redup" aria-hidden />
          </div>
          {r.cadangan ? (
            <div className="text-sm space-y-1">
              <div>Status: <b className="uppercase">{r.cadangan.status}</b> · {fmtWaktu(r.cadangan.waktu)}</div>
              <div className="text-xs teks-redup">
                Ukuran {(r.cadangan.ukuran / 1024).toFixed(0)} KB · {fmtAngka(r.cadangan.artikel)} artikel terverifikasi
              </div>
            </div>
          ) : (
            <div className="text-xs teks-redup">Belum ada catatan cadangan — klik "Backup PostgreSQL" untuk uji sekarang.</div>
          )}
        </div>
      </div>
<div className="kartu">
        <h3 className="kartu-judul">10 eksekusi sinkronisasi terakhir</h3>
        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr><th>Mulai</th><th>Sumber</th><th>Status</th><th className="text-right">Masuk</th><th className="text-right">Diterima</th><th>Catatan</th></tr>
            </thead>
            <tbody>
              {r.run_terakhir.map((x) => (
                <tr key={x.id}>
                  <td className="text-xs whitespace-nowrap">{fmtWaktu(x.mulai)}</td>
                  <td className="text-xs font-medium">{x.sumber}</td>
                  <td><span className="chip">{x.status}</span></td>
                  <td className="text-right tabular-nums text-xs">{x.jumlah_masuk}</td>
                  <td className="text-right tabular-nums text-xs">{x.jumlah_diterima}</td>
                  <td className="text-xs teks-redup max-w-sm truncate">{x.pesan || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

/* ================================================================ 2. Klien & Lisensi */
interface KonfigCrawler {
  berita_aktif: boolean; situs_opd_aktif: boolean; youtube_aktif: boolean
  meta_aktif: boolean; muse_aktif: boolean; ai_aktif: boolean
  youtube_maks_kata: number; youtube_jeda_detik: number
  situs_maks_per_siklus: number; situs_hari: number; sosmed_ai_maks_item: number
}

interface KlienItem {
  id: number; kode: string; nama: string; domain: string; aktif: boolean
  lisensi_mulai: string; lisensi_sampai: string
  kuota_kata_kunci: number; kuota_sumber: number; kuota_situs_opd: number
  batas_biaya_ai_harian: number; biaya_ai_hari_ini: number
  lembar_sosmed: string; lembar_platform: string; lembar_terakhir: string | null; meta_page_ids: string
  konfig_crawler: KonfigCrawler
  statistik: { pengguna: number; kata_kunci: number; opd: number; situs_opd: number; sumber: number; artikel: number; sosmed: number }
}

function KlienPanel() {
  const [items, setItems] = useState<KlienItem[] | null>(null)
  const [bukaForm, setBukaForm] = useState(false)
  const [editMuse, setEditMuse] = useState<KlienItem | null>(null)
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [tarikId, setTarikId] = useState<number | null>(null)

  const muat = useCallback(() => {
    api.get<{ items: KlienItem[] }>('/api/v1/pemilik/klien').then((j) => setItems(j.items)).catch(() => {})
  }, [])
  useEffect(() => { muat() }, [muat])

  async function simpanMuse(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!editMuse) return
    setPesan(null)
    const f = new FormData(e.currentTarget)
    try {
      const res = await api.patch<{ pesan: string }>(`/api/v1/pemilik/klien/${editMuse.id}`, {
        lembar_sosmed: String(f.get('lembar_sosmed') || ''),
        lembar_platform: String(f.get('lembar_platform') || 'tiktok'),
        batas_biaya_ai_harian: Number(f.get('batas_biaya_ai_harian') || editMuse.batas_biaya_ai_harian),
        konfig_crawler: {
          berita_aktif: f.get('berita_aktif') === 'on',
          situs_opd_aktif: f.get('situs_opd_aktif') === 'on',
          youtube_aktif: f.get('youtube_aktif') === 'on',
          meta_aktif: f.get('meta_aktif') === 'on',
          muse_aktif: f.get('muse_aktif') === 'on',
          ai_aktif: f.get('ai_aktif') === 'on',
          youtube_maks_kata: Number(f.get('youtube_maks_kata') || 25),
          youtube_jeda_detik: Number(f.get('youtube_jeda_detik') || 2),
          situs_maks_per_siklus: Number(f.get('situs_maks_per_siklus') || 15),
          situs_hari: Number(f.get('situs_hari') || 60),
          sosmed_ai_maks_item: Number(f.get('sosmed_ai_maks_item') || 40),
        },
      })
      setPesan({ ok: true, teks: res.pesan })
      setEditMuse(null)
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  async function tarikMuse(k: KlienItem) {
    setPesan(null)
    setTarikId(k.id)
    try {
      const res = await api.post<{ status: string; baru?: number; lolos_kata?: number; pesan?: string }>(`/api/v1/pemilik/klien/${k.id}/tarik-muse`)
      setPesan({
        ok: res.status === 'sukses' || res.status === 'cache_hit',
        teks: res.pesan || `Impor Muse ${k.nama}: ${res.baru ?? 0} konten baru (${res.lolos_kata ?? 0} cocok kata kunci).`,
      })
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    } finally {
      setTarikId(null)
    }
  }

  async function tambah(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setPesan(null)
    const form = e.currentTarget
    const f = new FormData(form)
    try {
      const res = await api.post<{ pesan: string }>('/api/v1/pemilik/klien', {
        kode: String(f.get('kode') || ''),
        nama: String(f.get('nama') || ''),
        domain: String(f.get('domain') || ''),
        lisensi_mulai: String(f.get('lisensi_mulai') || '2026-02-01'),
        lisensi_sampai: String(f.get('lisensi_sampai') || '2027-02-28'),
        kuota_kata_kunci: Number(f.get('kuota_kata_kunci') || 30),
        kuota_sumber: Number(f.get('kuota_sumber') || 25),
        kuota_situs_opd: Number(f.get('kuota_situs_opd') || 120),
        batas_biaya_ai_harian: Number(f.get('batas_biaya_ai_harian') || 50000),
        admin_username: String(f.get('admin_username') || '') || undefined,
        admin_nama: String(f.get('admin_nama') || '') || undefined,
        admin_sandi: String(f.get('admin_sandi') || '') || undefined,
      })
      form.reset()
      setBukaForm(false)
      setPesan({ ok: true, teks: res.pesan })
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  async function toggleAktif(k: KlienItem) {
    setPesan(null)
    try {
      const res = await api.patch<{ pesan: string }>(`/api/v1/pemilik/klien/${k.id}`, { aktif: !k.aktif })
      setPesan({ ok: true, teks: res.pesan })
      muat()
    } catch (err) {
      setPesan({ ok: false, teks: (err as Error).message })
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div>
          <h2 className="text-base font-bold">Manajemen Klien (Multi-Tenant)</h2>
          <p className="text-xs teks-redup">Tambah kabupaten/instansi penyewa baru beserta kuota anti-spam dan masa lisensinya.</p>
        </div>
        <button type="button" className="btn btn-pri btn-sm" onClick={() => setBukaForm((v) => !v)}>
          <Plus className="w-4 h-4" aria-hidden /> {bukaForm ? 'Tutup Form' : 'Tambah Klien Baru'}
        </button>
      </div>

      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}

      {editMuse && (
        <form className="kartu grid md:grid-cols-3 gap-3" onSubmit={simpanMuse}>
          <div className="md:col-span-3 flex items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold">Konfigurasi Crawler &amp; Muse — {editMuse.nama}</h3>
              <p className="text-xs teks-redup">Pengaturan khusus tenant ini (independen dari tenant lain): sumber aktif, kuota AI harian, batas YouTube, dan Google Sheet Muse.</p>
            </div>
            <button type="button" className="btn btn-sec btn-sm" onClick={() => setEditMuse(null)}>Tutup</button>
          </div>
          <div className="md:col-span-3 flex flex-wrap gap-4 py-1 text-xs">
            <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" name="berita_aktif" defaultChecked={editMuse.konfig_crawler?.berita_aktif ?? true} /> Berita Online</label>
            <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" name="situs_opd_aktif" defaultChecked={editMuse.konfig_crawler?.situs_opd_aktif ?? true} /> Website OPD</label>
            <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" name="youtube_aktif" defaultChecked={editMuse.konfig_crawler?.youtube_aktif ?? true} /> YouTube (Video &amp; Shorts)</label>
            <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" name="meta_aktif" defaultChecked={editMuse.konfig_crawler?.meta_aktif ?? true} /> Meta (IG &amp; FB)</label>
            <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" name="muse_aktif" defaultChecked={editMuse.konfig_crawler?.muse_aktif ?? true} /> TikTok (Muse Sheet)</label>
            <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" name="ai_aktif" defaultChecked={editMuse.konfig_crawler?.ai_aktif ?? true} /> Klasifikasi AI DeepSeek</label>
          </div>
          <label className="md:col-span-2">
            <span className="label">URL Google Sheet Muse (publik / anyone with link)</span>
            <input name="lembar_sosmed" className="inp" defaultValue={editMuse.lembar_sosmed || ''} placeholder="https://docs.google.com/spreadsheets/d/.../edit?gid=..." />
          </label>
          <label>
            <span className="label">Filter kolom platform Muse</span>
            <input name="lembar_platform" className="inp" defaultValue={editMuse.lembar_platform || 'tiktok'} placeholder="tiktok" />
          </label>
          <label>
            <span className="label">Batas biaya AI / hari (Rp)</span>
            <input name="batas_biaya_ai_harian" type="number" className="inp" defaultValue={editMuse.batas_biaya_ai_harian} />
          </label>
          <label>
            <span className="label">Maks kata kunci YouTube / siklus</span>
            <input name="youtube_maks_kata" type="number" className="inp" defaultValue={editMuse.konfig_crawler?.youtube_maks_kata ?? 25} />
          </label>
          <label>
            <span className="label">Jeda YouTube (detik)</span>
            <input name="youtube_jeda_detik" type="number" step="0.5" className="inp" defaultValue={editMuse.konfig_crawler?.youtube_jeda_detik ?? 2} />
          </label>
          <label>
            <span className="label">Maks situs OPD / siklus</span>
            <input name="situs_maks_per_siklus" type="number" className="inp" defaultValue={editMuse.konfig_crawler?.situs_maks_per_siklus ?? 15} />
          </label>
          <label>
            <span className="label">Rentang terbitan situs OPD (hari)</span>
            <input name="situs_hari" type="number" className="inp" defaultValue={editMuse.konfig_crawler?.situs_hari ?? 60} />
          </label>
          <label>
            <span className="label">Maks konten sosmed ke AI / siklus</span>
            <input name="sosmed_ai_maks_item" type="number" className="inp" defaultValue={editMuse.konfig_crawler?.sosmed_ai_maks_item ?? 40} />
          </label>
          <div className="md:col-span-3 flex gap-2">
            <button type="submit" className="btn btn-pri btn-sm">Simpan Konfigurasi Tenant</button>
            <button type="button" className="btn btn-sec btn-sm" onClick={() => setEditMuse(null)}>Batal</button>
          </div>
        </form>
      )}

      {bukaForm && (
        <form className="kartu grid md:grid-cols-3 gap-3" onSubmit={tambah}>
          <label><span className="label">Kode unik (slug)</span><input name="kode" className="inp" placeholder="pemkab-tulungagung" required /></label>
          <label><span className="label">Nama instansi</span><input name="nama" className="inp" placeholder="Pemerintah Kabupaten Tulungagung" required /></label>
          <label><span className="label">Domain dasbor klien</span><input name="domain" className="inp" placeholder="tulungagung.wonten.tech" /></label>
          <label><span className="label">Lisensi mulai</span><input name="lisensi_mulai" type="date" className="inp" defaultValue="2026-02-01" required /></label>
          <label><span className="label">Lisensi sampai</span><input name="lisensi_sampai" type="date" className="inp" defaultValue="2027-02-28" required /></label>
          <label><span className="label">Batas biaya AI / hari (Rp)</span><input name="batas_biaya_ai_harian" type="number" className="inp" defaultValue={50000} /></label>
          <label><span className="label">Kuota kata kunci</span><input name="kuota_kata_kunci" type="number" className="inp" defaultValue={30} /></label>
          <label><span className="label">Kuota sumber berita</span><input name="kuota_sumber" type="number" className="inp" defaultValue={25} /></label>
          <label><span className="label">Kuota situs OPD</span><input name="kuota_situs_opd" type="number" className="inp" defaultValue={120} /></label>
          <label><span className="label">Username admin awal (opsional)</span><input name="admin_username" className="inp" placeholder="admin_ta" /></label>
          <label><span className="label">Nama tampil admin</span><input name="admin_nama" className="inp" placeholder="Admin Diskominfo" /></label>
          <label><span className="label">Sandi awal admin (min. 10 karakter)</span><input name="admin_sandi" type="password" className="inp" placeholder="Sandi kuat…" /></label>
          <div className="md:col-span-3 flex gap-2">
            <button type="submit" className="btn btn-pri">Simpan Klien Baru</button>
          </div>
        </form>
      )}
<div className="kartu">
        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr>
                <th>Instansi / Kode</th>
                <th>Domain &amp; Lisensi</th>
                <th>Kuota &amp; Terpakai</th>
                <th>Data</th>
                <th>Status</th>
                <th className="text-right">Aksi</th>
              </tr>
            </thead>
            <tbody>
              {items?.map((k) => (
                <tr key={k.id}>
                  <td>
                    <div className="font-semibold">{k.nama}</div>
                    <div className="text-xs font-mono teks-redup">{k.kode}</div>
                  </td>
                  <td className="text-xs">
                    <div>{k.domain || '—'}</div>
                    <div className="teks-redup">{k.lisensi_mulai} s.d. {k.lisensi_sampai}</div>
                  </td>
                  <td className="text-xs space-y-0.5">
                    <div>Kata kunci: <b>{k.statistik.kata_kunci}/{k.kuota_kata_kunci}</b></div>
                    <div>Situs OPD: <b>{k.statistik.situs_opd}/{k.kuota_situs_opd}</b> · Sumber: <b>{k.statistik.sumber}/{k.kuota_sumber}</b></div>
                  </td>
                  <td className="text-xs space-y-0.5">
                    <div><Users className="w-3 h-3 inline mr-1" />{k.statistik.pengguna} akun · {k.statistik.opd} OPD</div>
                    <div className="teks-redup">{fmtAngka(k.statistik.artikel)} berita · {fmtAngka(k.statistik.sosmed ?? 0)} sosmed</div>
                    <div className="teks-redup">AI hari ini: <b>Rp {fmtAngka(Math.round(k.biaya_ai_hari_ini ?? 0))}</b> / Rp {fmtAngka(Math.round(k.batas_biaya_ai_harian))}</div>
                  </td>
                  <td>
                    <span className={`chip ${k.aktif ? 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/70 dark:text-emerald-200' : 'bg-rose-100 text-rose-900 dark:bg-rose-950/70 dark:text-rose-200'}`}>
                      {k.aktif ? 'aktif' : 'nonaktif'}
                    </span>
                  </td>
                  <td className="text-right space-x-1 whitespace-nowrap">
                    <button type="button" className="btn btn-sm" onClick={() => setEditMuse(k)}>
                      Konfig Crawler
                    </button>
                    {k.lembar_sosmed && (
                      <button type="button" className="btn btn-sm" disabled={tarikId === k.id} onClick={() => tarikMuse(k)}>
                        {tarikId === k.id ? 'Menarik…' : 'Tarik Muse'}
                      </button>
                    )}
                    <button type="button" className="btn btn-sm" onClick={() => toggleAktif(k)}>
                      {k.aktif ? 'Nonaktifkan' : 'Aktifkan'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!items && <div className="muat">Memuat daftar klien…</div>}
      </div>
    </div>
  )
}

/* ================================================================ 3. Moderasi Pantauan (Paginated) */
interface ItemPantauan {
  id: number; jenis: 'kata_kunci' | 'situs_opd' | 'sumber'; klien_id: number | null; klien: string
  judul: string; sub: string; aktif: boolean; dikecualikan: boolean; catatan_moderasi: string; dibuat: string | null
}
interface ResPantauan {
  jenis: string; total: number; halaman: number; per_halaman: number; items: ItemPantauan[]
}

function ModerasiPanel() {
  const [jenis, setJenis] = useState<'kata_kunci' | 'situs_opd' | 'sumber'>('kata_kunci')
  const [klienList, setKlienList] = useState<{ id: number; nama: string }[]>([])
  const [klienId, setKlienId] = useState('')
  const [status, setStatus] = useState('semua')
  const [q, setQ] = useState('')
  const [qDeb, setQDeb] = useState('')
  const [halaman, setHalaman] = useState(1)
  const [data, setData] = useState<ResPantauan | null>(null)
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [tick, setTick] = useState(0)

  useEffect(() => {
    const id = window.setTimeout(() => setQDeb(q), 250)
    return () => window.clearTimeout(id)
  }, [q])

  useEffect(() => {
    api.get<{ items: { id: number; nama: string }[] }>('/api/v1/pemilik/klien').then((j) => setKlienList(j.items)).catch(() => {})
  }, [])

  useEffect(() => {
    const ac = new AbortController()
    const p = new URLSearchParams({ jenis, status, halaman: String(halaman), per_halaman: '25' })
    if (klienId) p.set('klien_id', klienId)
    if (qDeb) p.set('q', qDeb)
    api.get<ResPantauan>(`/api/v1/pemilik/pantauan?${p}`, { signal: ac.signal })
      .then(setData)
      .catch((e) => { if ((e as Error).name !== 'AbortError') setPesan({ ok: false, teks: (e as Error).message }) })
    return () => ac.abort()
  }, [jenis, klienId, status, qDeb, halaman, tick])

  async function ubahModerasi(it: ItemPantauan, dikecualikan: boolean) {
    let catatan = ''
    if (dikecualikan) {
      const inp = window.prompt(`Alasan mengecualikan "${it.judul}" (opsional, mis. terlalu umum / spam):`, it.catatan_moderasi || 'terlalu umum / spam')
      if (inp === null) return
      catatan = inp
    }
    setPesan(null)
    try {
      await api.post(`/api/v1/pemilik/pantauan/${it.jenis}/${it.id}/moderasi`, { dikecualikan, catatan })
      setPesan({ ok: true, teks: dikecualikan ? `"${it.judul}" dikecualikan dari mesin crawler.` : `"${it.judul}" diaktifkan kembali.` })
      setTick((n) => n + 1)
    } catch (e) {
      setPesan({ ok: false, teks: (e as Error).message })
    }
  }

  const halMaks = data ? Math.max(1, Math.ceil(data.total / data.per_halaman)) : 1

  return (
    <div className="space-y-4">
      <div className="kartu space-y-3">
        <div className="flex flex-wrap gap-2 items-center">
          {([['kata_kunci', 'Kata Kunci'], ['situs_opd', 'Website OPD'], ['sumber', 'Sumber Berita']] as const).map(([k, l]) => (
            <button key={k} type="button" className={`btn btn-sm ${jenis === k ? 'btn-pri' : ''}`}
              onClick={() => { setJenis(k); setHalaman(1) }}>{l}</button>
          ))}
          <select className="inp max-w-52 !py-1.5 text-xs" value={klienId} onChange={(e) => { setKlienId(e.target.value); setHalaman(1) }}>
            <option value="">Semua klien</option>
            {jenis === 'sumber' && <option value="0">Global (Semua Klien)</option>}
            {klienList.map((k) => <option key={k.id} value={k.id}>{k.nama}</option>)}
          </select>
          <select className="inp max-w-40 !py-1.5 text-xs" value={status} onChange={(e) => { setStatus(e.target.value); setHalaman(1) }}>
            <option value="semua">Semua status</option>
            <option value="aktif">Aktif di crawler</option>
            <option value="dikecualikan">Dikecualikan</option>
          </select>
          <div className="relative flex-1 min-w-44">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 teks-redup" />
            <input className="inp !pl-8 !py-1.5 text-xs" placeholder="Cari kata kunci, OPD, atau URL…" value={q}
              onChange={(e) => { setQ(e.target.value); setHalaman(1) }} />
          </div>
        </div>
        {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      </div>
<div className="kartu">
        <div className="kartu-judul">
          <span>Daftar pantauan lintas klien</span>
          <span className="r">{data ? `${fmtAngka(data.total)} item · hal. ${data.halaman}/${halMaks}` : ''}</span>
        </div>
        <div className="tblwrap">
          <table className="tabel">
            <thead>
              <tr><th>Klien</th><th>Item Pantauan</th><th>Status Crawler</th><th>Alasan Moderasi</th><th className="text-right">Tindakan</th></tr>
            </thead>
            <tbody>
              {data?.items.map((it) => (
                <tr key={`${it.jenis}-${it.id}`}>
                  <td className="text-xs whitespace-nowrap">{it.klien}</td>
                  <td>
                    <div className="font-medium text-sm">{it.judul}</div>
                    <div className="text-xs teks-redup max-w-md truncate">{it.sub}</div>
                  </td>
                  <td>
                    {it.dikecualikan ? (
                      <span className="chip bg-amber-100 text-amber-900 border-amber-300 dark:bg-amber-950/70 dark:text-amber-200 gap-1">
                        <ShieldAlert className="w-3 h-3" /> dikecualikan
                      </span>
                    ) : (
                      <span className="chip bg-emerald-100 text-emerald-900 border-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-200 gap-1">
                        <CheckCircle2 className="w-3 h-3" /> aktif
                      </span>
                    )}
                  </td>
                  <td className="text-xs teks-redup max-w-xs truncate">{it.catatan_moderasi || '—'}</td>
                  <td className="text-right">
                    {it.dikecualikan ? (
                      <button type="button" className="btn btn-sm" onClick={() => ubahModerasi(it, false)}>Aktifkan</button>
                    ) : (
                      <button type="button" className="btn btn-sm text-amber-800 dark:text-amber-200" onClick={() => ubahModerasi(it, true)}>
                        Kecualikan
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!data && <div className="muat">Memuat daftar pantauan…</div>}
        {data && !data.items.length && <div className="muat">Tidak ada item yang cocok.</div>}
        {data && data.total > data.per_halaman && (
          <div className="flex justify-between items-center mt-3">
            <button type="button" className="btn btn-sm" disabled={data.halaman <= 1} onClick={() => setHalaman((h) => h - 1)}>Sebelumnya</button>
            <span className="text-xs teks-redup">Halaman {data.halaman} dari {halMaks}</span>
            <button type="button" className="btn btn-sm" disabled={data.halaman >= halMaks} onClick={() => setHalaman((h) => h + 1)}>Berikutnya</button>
          </div>
        )}
      </div>
    </div>
  )
}

/* ================================================================ 4. Penyedia AI (DeepSeek) */
interface AiInfo { url: string; model: string; siap: boolean; sumber: string; kunci_samar: string; kunci_ada: boolean }

function AiPanel() {
  const [info, setInfo] = useState<AiInfo | null>(null)
  const [url, setUrl] = useState('')
  const [model, setModel] = useState('')
  const [kunci, setKunci] = useState('')
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [jalan, setJalan] = useState(false)

  const muat = useCallback(() => {
    api.get<AiInfo>('/api/v1/admin/ai').then((j) => { setInfo(j); setUrl(j.url); setModel(j.model) }).catch(() => {})
  }, [])
  useEffect(() => { muat() }, [muat])

  async function simpan(e: React.FormEvent) {
    e.preventDefault(); setPesan(null); setJalan(true)
    try {
      const res = await api.post<AiInfo>('/api/v1/admin/ai', { url, model, kunci })
      setInfo(res); setKunci('')
      setPesan({ ok: true, teks: 'Konfigurasi penyedia AI tersimpan terenkripsi (AES-256-GCM).' })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) } finally { setJalan(false) }
  }

  async function uji() {
    setPesan(null); setJalan(true)
    try {
      const res = await api.post<{ ok: boolean; pesan: string }>('/api/v1/admin/ai/uji', { url, model, kunci: kunci || undefined })
      setPesan({ ok: res.ok, teks: res.pesan })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) } finally { setJalan(false) }
  }

  async function hapusKunci() {
    setPesan(null)
    try {
      setInfo(await api.delete<AiInfo>('/api/v1/admin/ai/kunci'))
      setPesan({ ok: true, teks: 'Kunci AI dihapus. Mesin berjalan dengan leksikon hingga kunci baru diisi.' })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  return (
    <div className="kartu max-w-2xl space-y-4">
      <div className="kartu-judul !mb-0">
        <span className="flex items-center gap-2"><KeyRound className="w-4 h-4" /> Konfigurasi Penyedia AI (DeepSeek / OpenAI-Compatible)</span>
        {info && (
          <span className={`chip ${info.siap ? 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/70 dark:text-emerald-200' : 'bg-amber-100 text-amber-900 dark:bg-amber-950/70 dark:text-amber-200'}`}>
            {info.siap ? `Siap (${info.kunci_samar})` : 'Belum dikonfigurasi'}
          </span>
        )}
      </div>
      <p className="text-xs teks-redup">
        Kunci API hanya dapat dilihat dan diatur melalui Konsol Pengelola ini. Klien tidak memiliki akses ke kunci maupun konfigurasi AI.
      </p>
      {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
      <form className="space-y-3" onSubmit={simpan}>
        <label className="block"><span className="label">URL Endpoint API</span><input className="inp" value={url} onChange={(e) => setUrl(e.target.value)} required /></label>
        <label className="block"><span className="label">Nama Model</span><input className="inp" value={model} onChange={(e) => setModel(e.target.value)} required /></label>
        <label className="block">
          <span className="label">API Key {info?.kunci_ada ? `(tersimpan: ${info.kunci_samar} — kosongkan untuk mempertahankan)` : ''}</span>
          <input type="password" className="inp" value={kunci} onChange={(e) => setKunci(e.target.value)} placeholder="sk-..." autoComplete="off" />
        </label>
        <div className="flex flex-wrap gap-2 pt-1">
          <button type="submit" className="btn btn-pri" disabled={jalan}>Simpan Konfigurasi</button>
          <button type="button" className="btn" onClick={uji} disabled={jalan}>Uji Koneksi AI</button>
          {info?.kunci_ada && <button type="button" className="btn text-rose-700 dark:text-rose-300" onClick={hapusKunci}>Hapus Kunci</button>}
        </div>
      </form>
    </div>
  )
}

interface MetaInfo { siap: boolean; token_ada: boolean; token_samar: string; ig_user_id: string; versi: string }

function MetaPanel() {
  const [info, setInfo] = useState<MetaInfo | null>(null)
  const [igId, setIgId] = useState('')
  const [versi, setVersi] = useState('v21.0')
  const [token, setToken] = useState('')
  const [pesan, setPesan] = useState<{ ok: boolean; teks: string } | null>(null)
  const [jalan, setJalan] = useState(false)

  useEffect(() => {
    api.get<MetaInfo>('/api/v1/pemilik/integrasi/meta').then((j) => {
      setInfo(j); setIgId(j.ig_user_id); setVersi(j.versi || 'v21.0')
    }).catch(() => {})
  }, [])

  async function simpan(e: React.FormEvent) {
    e.preventDefault(); setPesan(null); setJalan(true)
    try {
      const res = await api.post<MetaInfo>('/api/v1/pemilik/integrasi/meta', { ig_user_id: igId, versi, token })
      setInfo(res); setToken('')
      setPesan({ ok: true, teks: 'Konfigurasi Meta Graph API tersimpan terenkripsi (AES-256-GCM).' })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) } finally { setJalan(false) }
  }

  async function uji() {
    setPesan(null); setJalan(true)
    try {
      const res = await api.post<{ ok: boolean; pesan: string }>('/api/v1/pemilik/integrasi/meta/uji', { ig_user_id: igId, versi, token })
      setPesan({ ok: res.ok, teks: res.pesan })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) } finally { setJalan(false) }
  }

  async function hapusToken() {
    setPesan(null)
    try {
      setInfo(await api.delete<MetaInfo>('/api/v1/pemilik/integrasi/meta/token'))
      setPesan({ ok: true, teks: 'Token akses Meta dihapus.' })
    } catch (err) { setPesan({ ok: false, teks: (err as Error).message }) }
  }

  return (
    <div className="space-y-4">
      <div className="kartu max-w-2xl space-y-3">
        <div className="kartu-judul !mb-0">
          <span className="flex items-center gap-2"><KeyRound className="w-4 h-4" /> Meta Graph API (Instagram &amp; Facebook — Tanpa Komentar)</span>
          {info && (
            <span className={`chip ${info.siap ? 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/70 dark:text-emerald-200' : 'bg-amber-100 text-amber-900 dark:bg-amber-950/70 dark:text-amber-200'}`}>
              {info.siap ? `Siap (${info.token_samar})` : 'Belum diisi'}
            </span>
          )}
        </div>
        <p className="text-xs teks-redup">
          Dipakai untuk menarik postingan Instagram Hashtag &amp; halaman publik Meta secara resmi tanpa komentar.
        </p>
        {pesan && <div className={pesan.ok ? 'pesan-ok' : 'pesan-galat'}>{pesan.teks}</div>}
        <form className="space-y-3" onSubmit={simpan}>
          <div className="grid sm:grid-cols-2 gap-3">
            <label className="block"><span className="label">IG Business Account ID</span><input className="inp" value={igId} onChange={(e) => setIgId(e.target.value)} placeholder="17841400..." /></label>
            <label className="block"><span className="label">Versi Graph API</span><input className="inp" value={versi} onChange={(e) => setVersi(e.target.value)} placeholder="v21.0" /></label>
          </div>
          <label className="block">
            <span className="label">Access Token {info?.token_ada ? `(tersimpan: ${info.token_samar} — kosongkan untuk mempertahankan)` : ''}</span>
            <input type="password" className="inp" value={token} onChange={(e) => setToken(e.target.value)} placeholder="EAAG..." autoComplete="off" />
          </label>
          <div className="flex flex-wrap gap-2 pt-1">
            <button type="submit" className="btn btn-pri" disabled={jalan}>Simpan Meta API</button>
            <button type="button" className="btn" onClick={uji} disabled={jalan}>Uji Koneksi Meta</button>
            {info?.token_ada && <button type="button" className="btn text-rose-700 dark:text-rose-300" onClick={hapusToken}>Hapus Token</button>}
          </div>
        </form>
      </div>

      <div className="kartu max-w-2xl space-y-1">
        <div className="kartu-judul !mb-0">
          <span>YouTube (Video &amp; Shorts) — Otomatis Tanpa API Key</span>
          <span className="chip bg-emerald-100 text-emerald-900 dark:bg-emerald-950/70 dark:text-emerald-200">Aktif bawaan</span>
        </div>
        <p className="text-xs teks-redup">
          Mesin mencari Video Biasa &amp; YouTube Shorts terbaru secara publik berdasarkan kecocokan judul terhadap kata kunci aktif tiap klien (tanpa komentar), lalu divalidasi oleh DeepSeek AI. Untuk TikTok, atur URL Spreadsheet Muse pada menu <b>Klien &amp; Lisensi</b>.
        </p>
      </div>
    </div>
  )
}

/* ================================================================ 5. Jadwal, Parameter & Audit */
interface AuditRow { waktu: string; aktor: string; aksi: string; entitas: string; nilai_baru: string | null; ip: string }

function SistemAuditPanel() {
  const [audit, setAudit] = useState<{ rantai_sah: boolean; items: AuditRow[] } | null>(null)

  useEffect(() => {
    api.get<{ rantai_sah: boolean; items: AuditRow[] }>('/api/v1/admin/audit?batas=80').then(setAudit).catch(() => {})
  }, [])

  return (
    <div className="space-y-4">
      <JadwalCronPanel />
      <div className="kartu">
        <div className="kartu-judul">
          <span>Jejak Audit Global</span>
          {audit && (
            <span className={`chip ${audit.rantai_sah ? 'bg-emerald-100 text-emerald-900 dark:bg-emerald-950/70 dark:text-emerald-200' : 'bg-rose-100 text-rose-900 dark:bg-rose-950/70 dark:text-rose-200'}`}>
              {audit.rantai_sah ? 'Rantai hash sah' : 'Rantai terputus'}
            </span>
          )}
        </div>
        <div className="tblwrap">
          <table className="tabel">
            <thead><tr><th>Waktu</th><th>Aktor</th><th>Aksi</th><th>Entitas</th><th>Detail</th><th>IP</th></tr></thead>
            <tbody>
              {audit?.items.map((a, i) => (
                <tr key={i}>
                  <td className="text-xs whitespace-nowrap teks-redup">{fmtWaktu(a.waktu)}</td>
                  <td className="text-xs font-medium">{a.aktor}</td>
                  <td className="text-xs"><span className="chip">{a.aksi}</span></td>
                  <td className="text-xs max-w-xs truncate">{a.entitas}</td>
                  <td className="text-xs teks-redup max-w-xs truncate">{a.nilai_baru || '—'}</td>
                  <td className="text-xs font-mono teks-redup">{a.ip}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
