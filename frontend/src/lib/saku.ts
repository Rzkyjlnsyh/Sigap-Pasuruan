/* Lapisan animasi Saku (port saku.js): angka KPI berhitung naik.
   Pil menu meluncur diurus Shell.tsx karena butuh posisi NavLink. */

const fmt = (v: number, d: number) =>
  v.toLocaleString('id-ID', { minimumFractionDigits: d, maximumFractionDigits: d })

function hitung(el: HTMLElement) {
  if (el.dataset.skHitung) return
  const n = el.firstChild
  if (!n || n.nodeType !== Node.TEXT_NODE) return
  const asli = n.nodeValue ?? ''
  const m = asli.match(/^(\s*)(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d+))?(\s*)$/)
  if (!m) return
  const des = m[3]?.length ?? 0
  const nilai = parseFloat(m[2].replace(/\./g, '') + (m[3] ? '.' + m[3] : ''))
  el.dataset.skHitung = '1'
  if (!Number.isFinite(nilai) || nilai === 0) return
  const teks = n as Text
  const t0 = performance.now()
  const tik = (now: number) => {
    const t = Math.min(Math.max((now - t0) / 900, 0), 1)
    const e = 1 - Math.pow(1 - t, 4)
    if (el.firstChild !== teks) return // sudah digambar ulang aplikasi
    teks.nodeValue = t < 1 ? m[1] + fmt(nilai * e, des) + m[4] : asli
    if (t < 1) requestAnimationFrame(tik)
  }
  requestAnimationFrame(tik)
}

/** Amati <main>: KPI yang datang belakangan (data server) ikut berhitung. */
export function pasangSaku(akar: HTMLElement) {
  const mulai = () => akar.querySelectorAll<HTMLElement>('.kpi-v').forEach(hitung)
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
  mulai()
  const mo = new MutationObserver(mulai)
  mo.observe(akar, { childList: true, subtree: true, characterData: true })
  return () => mo.disconnect()
}
