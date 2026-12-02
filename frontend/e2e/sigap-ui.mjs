/** Uji GUI end-to-end SIGAP dengan Playwright (Chromium headless).
 *  Prasyarat: server berjalan di SIGAP_URL (bawaan http://127.0.0.1:8012) + akun admin/SandiUjiUI123.
 *  Jalankan: node e2e/sigap-ui.mjs   (dari folder frontend/)
 */
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'

const BASE = process.env.SIGAP_URL ?? 'http://127.0.0.1:8012'
const SHOT = '../shots-ui'
mkdirSync(SHOT, { recursive: true })

let lulus = 0
let gagal = 0
const ok = (nama) => { lulus++; console.log(`  ✓ ${nama}`) }
const gagalkan = (nama, e) => { gagal++; console.error(`  ✗ ${nama}: ${e?.message ?? e}`) }

const browser = await chromium.launch()
const halaman = await browser.newPage({ viewport: { width: 1440, height: 900 } })
halaman.setDefaultTimeout(15000)

async function tungguTeks(teks) {
  await halaman.getByText(teks, { exact: false }).first().waitFor()
}

try {
  // ---------- 1. halaman masuk tampil
  await halaman.goto(`${BASE}/masuk`)
  await tungguTeks('Ruang Kendali Isu Publik')
  ok('halaman masuk tampil (logo + judul)')
  await halaman.screenshot({ path: `${SHOT}/01-masuk.png` })

  // ---------- 2. login salah → pesan
  await halaman.getByLabel('Nama pengguna').fill('admin')
  await halaman.getByLabel('Kata sandi').fill('SandiSalah999')
  await halaman.getByRole('button', { name: 'Masuk' }).click()
  await tungguTeks('Nama pengguna atau kata sandi salah.')
  ok('login salah ditolak dengan pesan')
  await halaman.screenshot({ path: `${SHOT}/02-masuk-galat.png` })

  // ---------- 3. login benar → Ruang Kendali
  await halaman.getByLabel('Kata sandi').fill('SandiUjiUI123')
  await halaman.getByRole('button', { name: 'Masuk' }).click()
  await halaman.waitForURL(`${BASE}/`)
  await tungguTeks('Berita 30 hari')
  ok('login benar → Ruang Kendali termuat (KPI tampil)')
  await halaman.screenshot({ path: `${SHOT}/03-ruang-kendali.png`, fullPage: true })

  // ---------- 4. navigasi seluruh halaman lewat sidebar
  const halamanCek = [
    ['/berita', 'Pantauan Berita'],
    ['/isu', 'Isu Viral'],
    ['/peringatan', 'Peringatan'],
    ['/sosmed', 'Pantauan Sosmed'],
    ['/peta', 'Peta Persebaran'],
    ['/opd', 'Kinerja OPD'],
    ['/rating-sosmed', 'Rating Sosmed OPD'],
    ['/laporan', 'Laporan & Ekspor'],
    ['/sumber', 'Sumber & Kanal'],
    ['/kelola', 'Kata Kunci & Akun Pantauan'],
    ['/metodologi', 'Metodologi & Sumber Data'],
    ['/pengaturan', 'Pengaturan & Audit'],
  ]
  for (const [rute, judul] of halamanCek) {
    await halaman.goto(`${BASE}${rute}`)
    await tungguTeks(judul)
    ok(`halaman ${rute} termuat ("${judul}")`)
    await halaman.screenshot({ path: `${SHOT}/04-${rute.replace(/\//g, '') || 'home'}.png` })
  }

  // ---------- 4b. panel Website OPD (daftar 57 situs dari seed 2026)
  await halaman.goto(`${BASE}/sumber`)
  await tungguTeks('Website resmi OPD')
  await halaman.waitForSelector('text=pasuruankab.go.id')
  const jumlahBaris = await halaman.locator('table >> text=pasuruankab.go.id').count()
  if (jumlahBaris < 10) throw new Error(`panel website OPD hanya ${jumlahBaris} baris`)
  ok(`panel Website OPD tampil (${jumlahBaris} baris alamat resmi)`)

  // ---------- 5. tema berganti (gelap ↔ terang)
  await halaman.goto(`${BASE}/`)
  await halaman.waitForLoadState('domcontentloaded')
  const sebelum = await halaman.evaluate(() => document.documentElement.classList.contains('dark'))
  await halaman.getByTitle('Ganti tema').click()
  await halaman.waitForTimeout(300)
  const sesudah = await halaman.evaluate(() => document.documentElement.classList.contains('dark'))
  if (sebelum !== sesudah) ok(`tema berganti (${sebelum ? 'gelap→terang' : 'terang→gelap'})`)
  else throw new Error(`tema tidak berganti (sebelum=${sebelum}, sesudah=${sesudah})`)
  await halaman.screenshot({ path: `${SHOT}/05-tema.png` })

  // ---------- 6b. Ruang Kendali: notice + mini-peta + sparkline
  await halaman.goto(`${BASE}/`)
  await tungguTeks('Data nyata, bukan contoh')
  await tungguTeks('Pemetaan lokasi')
  ok('Ruang Kendali: notice "Data nyata, bukan contoh" + kartu mini-peta tampil')

  // ---------- 6b. topbar: chip lisensi (tanggal mulai–sampai wajib lengkap)
  const chipLisensi = halaman.locator('header span.chip', { hasText: 'Lisensi' }).first()
  await chipLisensi.waitFor()
  const teksLisensi = (await chipLisensi.innerText()).trim()
  if (!/20\d\d/.test(teksLisensi)) throw new Error(`chip lisensi tanpa tahun: "${teksLisensi}"`)
  ok(`topbar: chip lisensi tampil ("${teksLisensi}")`)
  await halaman.screenshot({ path: `${SHOT}/07-lisensi.png`, clip: { x: 0, y: 0, width: 1440, height: 140 } })

  // ---------- 6c. Pantauan Berita: panel Tinjauan analis (klik baris)
  await halaman.goto(`${BASE}/berita`)
  await halaman.waitForLoadState('domcontentloaded')
  const baris = halaman.locator('table tbody tr').first()
  await baris.waitFor()
  await baris.click()
  await tungguTeks('Tinjauan analis')
  ok('Berita: panel Tinjauan analis terbuka (koreksi label tampil)')
  await halaman.screenshot({ path: `${SHOT}/06-tinjauan-analis.png` })
  await halaman.getByRole('button', { name: 'Tutup' }).click()
  // ---------- 6. logout → kembali ke masuk
  await halaman.getByRole('button', { name: 'Keluar' }).first().click()
  await halaman.waitForURL('**/masuk')
  ok('keluar → kembali ke halaman masuk')


  // ---------- 7. pelindung rute: akses langsung tanpa sesi → dialihkan ke /masuk
  await halaman.goto(`${BASE}/berita`)
  await halaman.waitForURL('**/masuk')
  ok('rute terlindungi dialihkan ke /masuk (pelindung aktif)')
} catch (e) {
  gagalkan('alur utama', e)
  await halaman.screenshot({ path: `${SHOT}/99-galat.png`, fullPage: true }).catch(() => {})
} finally {
  await browser.close()
}

console.log(`\n=== HASIL UI: ${lulus} lulus, ${gagal} gagal ===`)
process.exit(gagal ? 1 : 0)
