import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  BadgeCheck, Bell, BookOpen, Building2, Download, FileText, Flame, KeyRound,
  LayoutDashboard, LogOut, Map, Menu, MessagesSquare, Moon, Newspaper, Printer, Rss,
  Search, Settings, Star, Sun, X,
  type LucideIcon,
} from 'lucide-react'
import { useSesi } from '../App'
import { api, fmtTanggal, fmtWaktu } from '../api/client'
import { pasangSaku } from '../lib/saku'
import { gantiTemaBertetes, keluarLalu } from '../lib/tema'

interface ItemMenu {
  ke: string
  label: string
  ikon: LucideIcon
  akhir?: boolean
  badge?: keyof Badge
}

/** Struktur & nama menu; badge diambil dari /api/v1/nav-badges. */
const MENU: { grup: string; item: ItemMenu[] }[] = [
  {
    grup: 'Pemantauan',
    item: [
      { ke: '/', label: 'Ruang Kendali', ikon: LayoutDashboard, akhir: true },
      { ke: '/peringatan', label: 'Peringatan', ikon: Bell, badge: 'peringatan_baru' },
      { ke: '/isu', label: 'Isu Viral', ikon: Flame },
      { ke: '/berita', label: 'Pantauan Berita', ikon: Newspaper, badge: 'berita' },
      { ke: '/sosmed', label: 'Pantauan Sosmed', ikon: MessagesSquare },
      { ke: '/peta', label: 'Peta Persebaran', ikon: Map },
    ],
  },
  {
    grup: 'Penilaian',
    item: [
      { ke: '/opd', label: 'Kinerja OPD', ikon: Building2 },
      { ke: '/rating-sosmed', label: 'Rating Sosmed OPD', ikon: Star },
      { ke: '/laporan', label: 'Laporan', ikon: FileText, badge: 'laporan' },
    ],
  },
  {
    grup: 'Kanal',
    item: [{ ke: '/sumber', label: 'Sumber & Kanal', ikon: Rss, badge: 'sumber' }],
  },
  {
    grup: 'Kelola',
    item: [{ ke: '/kelola', label: 'Kata Kunci & Akun', ikon: KeyRound }],
  },
  {
    grup: 'Sistem',
    item: [
      { ke: '/metodologi', label: 'Metodologi & Sumber Data', ikon: BookOpen },
      { ke: '/pengaturan', label: 'Pengaturan & Audit', ikon: Settings },
    ],
  },
]

interface Badge {
  peringatan_baru: number
  isu: number
  berita: number
  sumber: number
  laporan: number
}

interface Lisensi {
  klien: string
  mulai: string
  sampai: string
  hari_tersisa: number
  aktif: boolean
}

function labelHalamanAktif(pathname: string): string {
  for (const g of MENU) {
    for (const m of g.item) {
      if (m.akhir ? pathname === m.ke : pathname.startsWith(m.ke)) return m.label
    }
  }
  return 'SIGAP'
}

export default function Shell({ gelap, setGelap }: { gelap: boolean; setGelap: () => void }) {
  const { saya, keluar } = useSesi()
  const nav = useNavigate()
  const location = useLocation()

  const [badge, setBadge] = useState<Badge | null>(null)
  const [lisensi, setLisensi] = useState<Lisensi | null>(null)
  const [cari, setCari] = useState('')
  const [menuBuka, setMenuBuka] = useState(false)
  const [tergulir, setTergulir] = useState(false)
  const [kiniIso, setKiniIso] = useState(() => new Date().toISOString())

  const navDesktopRef = useRef<HTMLElement>(null)
  const scrollRef = useRef<HTMLDivElement>(null)
  const mainRef = useRef<HTMLElement>(null)
  const pilRef = useRef<HTMLSpanElement>(null)

  // Ambil badge navigasi & status lisensi (sudah ter-cache otomatis oleh api.get)
  useEffect(() => {
    const ac = new AbortController()
    api.get<Badge>('/api/v1/nav-badges', { signal: ac.signal }).then(setBadge).catch(() => {})
    api.get<Lisensi>('/api/v1/lisensi', { signal: ac.signal }).then(setLisensi).catch(() => {})
    return () => ac.abort()
  }, [location.pathname])

  // Jam WIB live di topbar (perbarui setiap 30 detik)
  useEffect(() => {
    const id = window.setInterval(() => setKiniIso(new Date().toISOString()), 30_000)
    return () => window.clearInterval(id)
  }, [])

  // Pantau scroll jendela untuk layar mobile/tablet (< 1024px)
  useEffect(() => {
    const onWinScroll = () => {
      if (window.innerWidth < 1024) setTergulir(window.scrollY > 4)
    }
    window.addEventListener('scroll', onWinScroll, { passive: true })
    return () => window.removeEventListener('scroll', onWinScroll)
  }, [])

  // Reset gulir ke atas dan tutup drawer setiap kali berpindah halaman
  useEffect(() => {
    setMenuBuka(false)
    setTergulir(false)
    scrollRef.current?.scrollTo({ top: 0 })
    if (window.innerWidth < 1024) window.scrollTo({ top: 0 })
  }, [location.pathname])

  // Tutup drawer mobile saat Escape ditekan + kunci scroll body saat drawer terbuka
  useEffect(() => {
    if (!menuBuka) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuBuka(false)
    }
    document.addEventListener('keydown', onKey)
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = prevOverflow
    }
  }, [menuBuka])

  // Pil meluncur ke menu aktif pada sidebar desktop (FLIP sederhana)
  useEffect(() => {
    const posisikanPil = () => {
      const el = navDesktopRef.current?.querySelector<HTMLElement>('.sk-link.on')
      const pil = pilRef.current
      if (!el || !pil || !el.offsetParent) {
        if (pil) pil.style.opacity = '0'
        return
      }
      pil.style.opacity = '1'
      pil.style.transform = `translateY(${el.offsetTop}px)`
      pil.style.height = `${el.offsetHeight}px`
    }
    posisikanPil()
    window.addEventListener('resize', posisikanPil)
    return () => window.removeEventListener('resize', posisikanPil)
  }, [location.pathname, badge])

  // Angka KPI berhitung naik
  useEffect(() => {
    const isi = mainRef.current
    return isi ? pasangSaku(isi) : undefined
  }, [])

  function pindah(e: React.MouseEvent, ke: string) {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return
    e.preventDefault()
    setMenuBuka(false)
    if (ke === location.pathname) return
    keluarLalu(mainRef.current, () => nav(ke))
  }

  function cariSekarang(e: React.FormEvent) {
    e.preventDefault()
    if (cari.trim()) {
      setMenuBuka(false)
      nav(`/berita?q=${encodeURIComponent(cari.trim())}`)
    }
  }

  async function prosesKeluar() {
    await keluar()
    nav('/masuk')
  }

  const warnaLisensi = !lisensi
    ? ''
    : !lisensi.aktif
      ? 'bg-rose-100 text-rose-900 border-rose-200 dark:bg-rose-950/80 dark:text-rose-200 dark:border-rose-800/60'
      : lisensi.hari_tersisa <= 30
        ? 'bg-amber-100 text-amber-900 border-amber-200 dark:bg-amber-950/80 dark:text-amber-200 dark:border-amber-800/60'
        : 'bg-emerald-100 text-emerald-900 border-emerald-200 dark:bg-emerald-950/80 dark:text-emerald-200 dark:border-emerald-800/60'

  const judulAktif = labelHalamanAktif(location.pathname)

  const renderDaftarMenu = (denganPil: boolean) => (
    <>
      {denganPil && <span ref={pilRef} className="sk-pil" aria-hidden />}
      {MENU.map((g) => (
        <div key={g.grup}>
          <div className="sk-sec uppercase">{g.grup}</div>
          {g.item.map((m) => (
            <NavLink
              key={m.ke}
              to={m.ke}
              end={m.akhir}
              onClick={(e) => pindah(e, m.ke)}
              className={({ isActive }) =>
                `sk-link flex items-center gap-2.5 px-3 text-sm ${isActive ? 'on' : ''}`
              }
            >
              {({ isActive }) => (
                <>
                  <m.ikon className="w-4 h-4 shrink-0 opacity-85" aria-hidden />
                  <span className="flex-1 truncate">{m.label}</span>
                  {m.badge && badge && (badge[m.badge] ?? 0) > 0 && (
                    <span
                      className={`min-w-5 text-center text-[10px] rounded-full px-1.5 py-0.5 font-bold tabular-nums ${
                        isActive
                          ? 'sk-badge-on'
                          : 'bg-sigap-100 text-sigap-800 dark:bg-sigap-900/50 dark:text-sigap-200'
                      }`}
                    >
                      {badge[m.badge]}
                    </span>
                  )}
                </>
              )}
            </NavLink>
          ))}
        </div>
      ))}
    </>
  )

  const renderKartuPengguna = () => (
    <div className="border-t border-[var(--sk-line)] pt-3 mt-2 px-1 flex items-center gap-2.5">
      <div className="w-8 h-8 rounded-full bg-sigap-600 text-white grid place-items-center text-xs font-bold shrink-0">
        {(saya?.nama ?? 'P').slice(0, 2).toUpperCase()}
      </div>
      <div className="flex-1 min-w-0 leading-tight">
        <b className="text-xs block truncate">{saya?.nama}</b>
        <span className="text-[11px] teks-redup capitalize block truncate">{saya?.peran}</span>
      </div>
      <button
        type="button"
        className="sk-tool-btn"
        title="Keluar"
        aria-label="Keluar"
        onClick={prosesKeluar}
      >
        <LogOut className="w-4 h-4" />
      </button>
    </div>
  )

  return (
    <div className="sk-shell">
      {/* Sidebar tetap di kiri pada layar Desktop (≥ 1024px) */}
      <aside className="sk-rail hidden lg:flex flex-col w-60 shrink-0 h-full" aria-label="Navigasi utama">
        <div className="flex items-center gap-2.5 px-2 pb-3 mb-1 border-b border-[var(--sk-line)]">
          <img
            src="/logo-pasuruan.png"
            alt="Logo Kabupaten Pasuruan"
            className="w-9 h-9 rounded-lg object-contain bg-white p-0.5 border border-[var(--sk-line)] shrink-0"
          />
          <div className="leading-tight min-w-0">
            <b className="text-sm block truncate">SIGAP PASURUAN</b>
            <div className="text-[11px] teks-redup truncate">Ruang Kendali Isu Publik</div>
          </div>
        </div>
        <nav ref={navDesktopRef} className="sk-nav flex-1 min-h-0 overflow-y-auto py-1 space-y-1.5">
          {renderDaftarMenu(true)}
        </nav>
        {renderKartuPengguna()}
      </aside>

      {/* Drawer Sidebar responsif untuk Mobile & Tablet (< 1024px) */}
      {menuBuka && <div className="sk-backdrop lg:hidden" onClick={() => setMenuBuka(false)} aria-hidden />}
      <aside
        className={`sk-rail sk-rail-drawer lg:hidden ${menuBuka ? 'terbuka' : ''}`}
        aria-label="Navigasi seluler"
        aria-hidden={!menuBuka}
      >
        <div className="flex items-center justify-between gap-2 px-2 pb-3 mb-1 border-b border-[var(--sk-line)]">
          <div className="flex items-center gap-2.5 min-w-0">
            <img
              src="/logo-pasuruan.png"
              alt="Logo Kabupaten Pasuruan"
              className="w-8 h-8 rounded-lg object-contain bg-white p-0.5 border border-[var(--sk-line)] shrink-0"
            />
            <div className="leading-tight min-w-0">
              <b className="text-sm block truncate">SIGAP PASURUAN</b>
              <div className="text-[11px] teks-redup truncate">Ruang Kendali</div>
            </div>
          </div>
          <button
            type="button"
            className="sk-tool-btn"
            onClick={() => setMenuBuka(false)}
            aria-label="Tutup menu"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <nav className="sk-nav flex-1 min-h-0 overflow-y-auto py-1 space-y-1.5">
          {renderDaftarMenu(false)}
        </nav>
        {renderKartuPengguna()}
      </aside>

      {/* Area kanan: Topbar solid/frosted adaptif + viewport konten yang menggulir independen */}
      <div className="sk-stage">
        <header className={`sk-top ${tergulir ? 'tergulir' : ''}`}>
          <div className="sk-topbar flex items-center justify-between px-3 py-2.5 lg:px-5 lg:py-3">
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                className="sk-tool-btn lg:hidden border border-[var(--sk-line)] bg-[var(--sk-card)]"
                onClick={() => setMenuBuka(true)}
                aria-label="Buka menu navigasi"
                aria-expanded={menuBuka}
              >
                <Menu className="w-4 h-4" />
              </button>
              <span className="sk-topbar-title truncate">{judulAktif}</span>
            </div>

            <form
              onSubmit={cariSekarang}
              className="search-pil hidden sm:flex items-center flex-1 max-w-sm mx-2"
            >
              <Search className="w-3.5 h-3.5 ml-2.5 teks-redup shrink-0" aria-hidden />
              <input
                className="inp !py-1.5 !pl-2 !pr-3 text-xs sm:text-sm"
                placeholder="Cari judul, OPD, lokasi…"
                value={cari}
                onChange={(e) => setCari(e.target.value)}
                aria-label="Pencarian berita"
              />
            </form>

            <div className="flex items-center gap-2 shrink-0">
              <span className="hidden md:inline-flex items-center gap-1.5 text-xs teks-redup whitespace-nowrap">
                <i className="w-1.5 h-1.5 rounded-full bg-sigap-500 inline-block" />
                {fmtWaktu(kiniIso)} WIB
              </span>

              {lisensi && (
                <span className={`hidden xl:inline-flex items-center gap-1.5 chip whitespace-nowrap ${warnaLisensi}`}>
                  <BadgeCheck className="w-3.5 h-3.5 shrink-0" aria-hidden />
                  {lisensi.aktif
                    ? `Lisensi aktif s.d. ${fmtTanggal(lisensi.sampai)}`
                    : `Lisensi berakhir ${fmtTanggal(lisensi.sampai)}`}
                </span>
              )}

              <div className="sk-tools">
                <button
                  type="button"
                  className="sk-tool-btn"
                  onClick={(e) => gantiTemaBertetes(e.currentTarget, setGelap)}
                  title={gelap ? 'Beralih ke mode terang' : 'Beralih ke mode gelap'}
                  aria-label="Ganti tema"
                >
                  {gelap ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
                </button>
                <button
                  type="button"
                  className="sk-tool-btn hidden sm:inline-flex"
                  onClick={() => window.print()}
                  title="Cetak halaman"
                  aria-label="Cetak"
                >
                  <Printer className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  className="sk-tool-btn hidden sm:inline-flex"
                  onClick={() => nav('/laporan')}
                  title="Unduh laporan & data"
                  aria-label="Unduh data"
                >
                  <Download className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  className="sk-tool-btn"
                  onClick={prosesKeluar}
                  title="Keluar"
                  aria-label="Keluar"
                >
                  <LogOut className="w-4 h-4" aria-hidden />
                  <span className="hidden md:inline">Keluar</span>
                </button>
              </div>
            </div>
          </div>
        </header>

        <div
          ref={scrollRef}
          className="sk-scroll"
          onScroll={(e) => setTergulir(e.currentTarget.scrollTop > 4)}
        >
          <main ref={mainRef} className="sk-view p-4 lg:p-6 max-w-[1500px] w-full mx-auto">
            <Outlet />
          </main>
          <footer className="px-4 lg:px-6 py-3.5 text-[11px] teks-redup border-t border-[var(--sk-line)] max-w-[1500px] w-full mx-auto">
            SIGAP Pasuruan v2 · data dari basis resmi · angka otomatis dapat dikoreksi analis · bukan penilaian resmi
          </footer>
        </div>
      </div>
    </div>
  )
}

export { api }
