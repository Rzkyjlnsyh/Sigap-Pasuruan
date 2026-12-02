import { chromium } from 'playwright';

const ROUTES = [
  '/', '/berita', '/isu', '/peringatan', '/peta', '/sosmed', '/opd',
  '/rating-sosmed', '/laporan', '/sumber', '/kelola', '/metodologi', '/pengaturan',
];

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
let route = '';
const problems = [];
page.on('console', (m) => { if (m.type() === 'error') problems.push(`${route} CONSOLE ${m.text().slice(0,160)}`); });
page.on('pageerror', (e) => problems.push(`${route} PAGEERROR ${String(e).slice(0,160)}`));
page.on('response', (r) => {
  const u = new URL(r.url());
  if (u.pathname.startsWith('/api') && r.status() >= 400 && route)
    problems.push(`${route} HTTP ${r.status()} ${u.pathname}${u.search}`);
});

await page.goto('http://localhost:5173/masuk');
await page.getByLabel('Nama pengguna').fill('admin');
await page.getByLabel('Kata sandi').fill('SandiUjiUI123');
await page.getByRole('button', { name: 'Masuk' }).click();
await page.waitForURL('http://localhost:5173/');

const out = [];
for (const r of ROUTES) {
  route = r;
  await page.goto('http://localhost:5173' + r, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1800);
  const info = await page.evaluate(() => {
    const h = [...document.querySelectorAll('h1,h2')].map((e) => e.innerText.trim()).filter(Boolean);
    const txt = (document.body.innerText || '').replace(/\n{2,}/g, '\n');
    const low = txt.toLowerCase();
    const empty = low.match(/(belum ada|tidak ada data|kosong|no data|belum tersedia)[^\n]{0,80}/g) || [];
    const angka = (txt.match(/\b\d[\d.,]*\b/g) || []).length;
    const nan = (txt.match(/NaN|undefined|Infinity/g) || []).length;
    const btn = document.querySelectorAll('button').length;
    return {
      h: h.slice(0, 6), svg: document.querySelectorAll('svg.recharts-surface').length,
      table: document.querySelectorAll('table').length, rows: document.querySelectorAll('tbody tr').length,
      canv: document.querySelectorAll('canvas').length, imgs: document.querySelectorAll('img').length,
      btn, angka, nan, empty: [...new Set(empty)].slice(0, 4),
      menu: (document.querySelector('nav a[aria-current], nav [aria-current="page"]')?.innerText || '').trim(),
      head: txt.split('\n').slice(0, 3).join(' | ').slice(0, 120),
    };
  });
  out.push(`${r}\tmenu=${info.menu}\th=${JSON.stringify(info.h)}\nsvg=${info.svg} table=${info.table} rows=${info.rows} canvas=${info.canv} img=${info.imgs} btn=${info.btn} angka=${info.angka} NaN/undef=${info.nan} empty=${JSON.stringify(info.empty)}\nhead: ${info.head}`);
}
console.log(out.join('\n\n'));
console.log('---- problems (' + problems.length + ') ----');
console.log([...new Set(problems)].join('\n') || '(none)');
await browser.close();
