import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useNavigate, useLocation } from 'react-router-dom'
import {
  BadgeCheck, Bell, BookOpen, Building2, Download, FileText, Flame, KeyRound,
  LayoutDashboard, LogOut, Map, MessagesSquare, Moon, Newspaper, Printer, Rss, Settings, Star, Sun,
  type LucideIcon,
} from 'lucide-react'
import { useSesi } from '../App'
import { api, fmtTanggal, fmtWaktu } from '../api/client'
import { pasangSaku } from '../lib/saku'
import { gantiTemaBertetes, keluarLalu } from '../lib/tema'

/** Struktur & nama menu persis video demo; badge diambil dari /nav-badges. */
const MENU: { grup: string; item: { ke: string; label: string; ikon: LucideIcon; akhir?: boolean; badge?: keyof Badge }[] }[] = [
  { grup: 'Pemantauan', item: [
    { ke: '/', label: 'Ruang Kendali', ikon: LayoutDashboard, akhir: true },
    { ke: '/peringatan', label: 'Peringatan', ikon: Bell, badge: 'peringatan_baru' },
    { ke: '/isu', label: 'Isu Viral', ikon: Flame },
    { ke: '/berita', label: 'Pantauan Berita', ikon: Newspaper, badge: 'berita' },
    { ke: '/sosmed', label: 'Pantauan Sosmed', ikon: MessagesSquare },
    { ke: '/peta', label: 'Peta Persebaran', ikon: Map },
  ] },
  { grup: 'Penilaian', item: [
    { ke: '/opd', label: 'Kinerja OPD', ikon: Building2 },
    { ke: '/rating-sosmed', label: 'Rating Sosmed OPD', ikon: Star },
    { ke: '/laporan', label: 'Laporan', ikon: FileText, badge: 'laporan' },
  ] },
  { grup: 'Kanal', item: [
    { ke: '/sumber', label: 'Sumber & Kanal', ikon: Rss, badge: 'sumber' },
  ] },
  { grup: 'Kelola', item: [
    { ke: '/kelola', label: 'Kata Kunci & Akun', ikon: KeyRound },
  ] },
  { grup: 'Sistem', item: [
    { ke: '/metodologi', label: 'Metodologi & Sumber Data', ikon: BookOpen },
    { ke: '/pengaturan', label: 'Pengaturan & Audit', ikon: Settings },
  ] },
]

interface Badge { peringatan_baru: number; isu: number; berita: number; sumber: number; laporan: number }
interface Lisensi { klien: string; mulai: string; sampai: string; hari_tersisa: number; aktif: boolean }

export default function Shell({ gelap, setGelap }: { gelap: boolean; setGelap: () => void }) {
  const { saya, keluar } = useSesi()
  const nav = useNavigate()
  const location = useLocation()
  const [badge, setBadge] = useState<Badge | null>(null)
  const [lisensi, setLisensi] = useState<Lisensi | null>(null)
  const [cari, setCari] = useState('')
  const navRef = useRef<HTMLElement>(null)
  const mainRef = useRef<HTMLElement>(null)
  const pilRef = useRef<HTMLSpanElement>(null)

  useEffect(() => {
    api.get<Badge>('/api/v1/nav-badges').then(setBadge).catch(() => {})
    api.get<Lisensi>('/api/v1/lisensi').then(setLisensi).catch(() => {})
  }, [])

  // pil hitam meluncur ke menu aktif (port saku.js: geserPil)
  useEffect(() => {
    const el = navRef.current?.querySelector<HTMLElement>('.sk-link.on')
    const pil = pilRef.current
    if (!el || !pil || !el.offsetParent) { if (pil) pil.style.opacity = '0'; return }
    pil.style.opacity = '1'
    pil.style.transform = `translateY(${el.offsetTop}px)`
    pil.style.height = `${el.offsetHeight}px`
  }, [location.pathname, badge])

  // angka KPI berhitung naik
  useEffect(() => {
    const isi = document.querySelector<HTMLElement>('main')
    return isi ? pasangSaku(isi) : undefined
  }, [])

  function pindah(e: React.MouseEvent, ke: string) {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return
    e.preventDefault()
    keluarLalu(mainRef.current, () => nav(ke))
  }

  async function cariSekarang(e: React.FormEvent) {
    e.preventDefault()
    if (cari.trim()) nav(`/berita?q=${encodeURIComponent(cari.trim())}`)
  }

  const warnaLisensi = !lisensi ? '' : !lisensi.aktif
    ? 'bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300'
    : lisensi.hari_tersisa <= 30
      ? 'bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300'
      : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300'

  return (
    <div className="sk-shell flex">
      <aside className="sk-rail hidden md:flex flex-col w-60 shrink-0">
        <div className="flex items-center gap-2.5 px-4 py-4 border-b border-stone-200 dark:border-stone-800">
          <img src="/logo-pasuruan.png" alt="Logo Pasuruan" className="w-9 h-9 rounded-lg object-contain bg-white" />
          <div className="leading-tight">
            <b className="text-sm">SIGAP PASURUAN</b>
            <div className="text-[11px] text-stone-500">Ruang Kendali Isu Publik</div>
          </div>
        </div>
        <nav ref={navRef} className="sk-nav relative flex-1 overflow-y-auto py-3 px-2 space-y-3">
          <span ref={pilRef} className="sk-pil" aria-hidden />
          {MENU.map((g) => (
            <div key={g.grup}>
              <div className="sk-sec px-2.5 mb-1 text-[10px] font-bold uppercase tracking-wider">{g.grup}</div>
              {g.item.map((m) => (
                <NavLink key={m.ke} to={m.ke} end={m.akhir} onClick={(e) => pindah(e, m.ke)}
                  className={({ isActive }) =>
                  `sk-link flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-sm mb-0.5 ${isActive ? 'on' : ''}`}>
                  <m.ikon className="w-4 h-4 shrink-0 opacity-80" aria-hidden />
                  <span className="flex-1">{m.label}</span>
                  {m.badge && badge && (badge[m.badge] ?? 0) > 0 && (
                    <span className={`min-w-5 text-center text-[10px] rounded-full px-1.5 py-0.5 font-bold ${m.ke === location.pathname ? 'text-white' : 'bg-sigap-100 text-sigap-700 dark:bg-sigap-900/40 dark:text-sigap-300'}`}>
                      {badge[m.badge]}
                    </span>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="border-t border-stone-200 dark:border-stone-800 p-3 flex items-center gap-2">
          <div className="w-8 h-8 rounded-full bg-sigap-600 text-white grid place-items-center text-xs font-bold">
            {(saya?.nama ?? 'P').slice(0, 2).toUpperCase()}
          </div>
          <div className="flex-1 min-w-0 leading-tight">
            <b className="text-xs block truncate">{saya?.nama}</b>
            <span className="text-[11px] text-stone-500 capitalize">{saya?.peran}</span>
          </div>
          <button className="btn btn-sm" title="Keluar" aria-label="Keluar"
            onClick={async () => { await keluar(); nav('/masuk') }}><LogOut className="w-4 h-4" /></button>
        </div>
      </aside>
      <div className="flex-1 min-w-0 flex flex-col">
              <header className="sk-top sticky top-0 z-20 w-full">
                <div className="sk-topbar flex items-center justify-between p-4 md:p-6">
                  <h1>SIGAP</h1>
                  <form onSubmit={cariSekarang} className="search-pil hidden sm:flex flex-1 max-w-md">
                    <input className="inp !py-1.5" placeholder="Cari judul, OPD, lokasi…" value={cari}
                      onChange={(e) => setCari(e.target.value)} aria-label="Pencarian berita" />
                  </form>
                  <div className="flex-1" />
                  <span className="hidden sm:inline-flex items-center gap-1.5 text-xs text-stone-500 mr-1">
                    <i className="w-1.5 h-1.5 rounded-full bg-sigap-500 inline-block" />{fmtWaktu(new Date().toISOString())} WIB
                  </span>
                  {lisensi && (
                    <span className={`hidden lg:inline-flex items-center gap-1.5 chip ${warnaLisensi}`} style={{ color: 'var(--sk-ink-fg)' }}>
                      <BadgeCheck className="w-3.5 h-3.5" aria-hidden />
                      {lisensi.aktif
                        ? `Lisensi aktif dari ${fmtTanggal(lisensi.mulai)} sampai ${fmtTanggal(lisensi.sampai)}`
                        : `Lisensi berakhir ${fmtTanggal(lisensi.sampai)}`}
                    </span>
                  )}
                  <div className="sk-tools">
                    <button className="btn btn-sm" onClick={(e) => gantiTemaBertetes(e.currentTarget, setGelap)} title="Ganti tema" aria-label="Ganti tema">
                      {gelap ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
                    </button>
                    <button className="btn btn-sm" onClick={() => window.print()} title="Cetak" aria-label="Cetak">
                      <Printer className="w-4 h-4" />
                    </button>
                    <button className="btn btn-sm" onClick={() => nav('/laporan')} title="Unduh data" aria-label="Unduh data">
                      <Download className="w-4 h-4" />
                    </button>
                    <button className="btn btn-sm" onClick={async () => { await keluar(); nav('/masuk') }} aria-label="Keluar">
                      <LogOut className="w-4 h-4 md:hidden" aria-hidden /><span className="hidden md:inline">Keluar</span>
                    </button>
                  </div>
                </div>
                <div className="md:hidden px-4 pb-2 flex gap-1.5 overflow-x-auto">
                  {MENU.flatMap((g) => g.item).map((m) => (
                    <NavLink key={m.ke} to={m.ke} end={m.akhir} className={({ isActive }) =>
                      `whitespace-nowrap chip inline-flex items-center gap-1 ${isActive ? 'chip-on' : 'chip-click'}`}>
                      <m.ikon className="w-3.5 h-3.5" aria-hidden />{m.label}</NavLink>
                  ))}
                </div>
              </header>
              <main ref={mainRef} className="sk-view flex-1 p-4 md:p-6 max-w-[1500px] w-full mx-auto">
                <Outlet />
              </main>
        <footer className="px-4 py-3 text-[11px] text-stone-400 border-t border-stone-200 dark:border-stone-800">
          SIGAP Pasuruan v2 · data dari basis resmi · angka otomatis dapat dikoreksi analis · bukan penilaian resmi
        </footer>
      </div>
    </div>
  )
}

export { api }
