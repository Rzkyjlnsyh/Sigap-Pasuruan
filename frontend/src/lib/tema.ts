/* Port animasi prototipe: transisi tema "tetesan" (View Transitions) dan
   animasi keluar sebelum pindah halaman. Tanpa dependensi, aman bila API
   tidak tersedia (Safari lama) — tema tetap berganti tanpa animasi. */

export const hematGerak = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** Bentuk blob organik (7 titik, kurva Bezier) untuk mask transisi tema. */
function tetesan(): string {
  const n = 7
  const titik: [number, number][] = []
  const rot = Math.random() * 6
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2 + rot
    const r = (i % 2 ? 66 : 88) + Math.random() * 12 - 6
    titik.push([100 + r * Math.cos(a), 100 + r * Math.sin(a)])
  }
  const P = (i: number) => titik[(i + n) % n]
  const f = (v: number) => v.toFixed(1)
  let d = `M${f(titik[0][0])} ${f(titik[0][1])}`
  for (let i = 0; i < n; i++) {
    const p0 = P(i - 1), p1 = P(i), p2 = P(i + 1), p3 = P(i + 2)
    d += ` C${f(p1[0] + (p2[0] - p0[0]) / 6)} ${f(p1[1] + (p2[1] - p0[1]) / 6)} ` +
         `${f(p2[0] - (p3[0] - p1[0]) / 6)} ${f(p2[1] - (p3[1] - p1[1]) / 6)} ${f(p2[0])} ${f(p2[1])}`
  }
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 200'><path d='${d}Z'/></svg>`
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}")`
}

interface TransisiTampilan {
  ready: Promise<void>
  finished: Promise<void>
}

/** Ganti tema dengan mask blob yang meluas dari titik `asal` (tombol tema). */
export function gantiTemaBertetes(asal: Element | null, ubah: () => void): void {
  const svt = (document as unknown as {
    startViewTransition?: (cb: () => void) => TransisiTampilan
  }).startViewTransition
  if (hematGerak() || !svt) { ubah(); return }
  const root = document.documentElement
  const r = asal?.getBoundingClientRect()
  const x = r ? r.left + r.width / 2 : window.innerWidth - 40
  const y = r ? r.top + r.height / 2 : 40
  const R = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y))
  const S = (R * 2) / 0.58

  root.style.setProperty('--blob', tetesan())
  root.classList.add('sk-vt')
  const vt = svt.call(document, ubah)
  vt.ready
    .then(() => {
      const ukuran = ['0px 0px', `${S}px ${S}px`]
      const posisi = [`${x}px ${y}px`, `${x - S / 2}px ${y - S / 2}px`]
      root.animate(
        { maskSize: ukuran, maskPosition: posisi, WebkitMaskSize: ukuran, WebkitMaskPosition: posisi } as unknown as Keyframe[],
        { duration: 1150, easing: 'cubic-bezier(.75,0,.25,1)', pseudoElement: '::view-transition-new(root)' },
      )
    })
    .catch(() => {})
  vt.finished.finally(() => root.classList.remove('sk-vt'))
}

/** Animasi pudar-blur singkat sebelum konten halaman diganti. */
export function keluarLalu(main: HTMLElement | null, lanjut: () => void): void {
  if (!main || hematGerak()) { lanjut(); return }
  main.classList.add('sk-keluar')
  window.setTimeout(() => {
    main.classList.remove('sk-keluar')
    lanjut()
  }, 210)
}
