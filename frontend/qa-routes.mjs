import { chromium } from 'playwright';

const ROUTES = [
  '/', '/berita', '/isu', '/peringatan', '/peta', '/sosmed', '/opd',
  '/laporan', '/sumber', '/kelola', '/pengaturan', '/analis', '/metodologi',
];

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const problems = [];
let route = '';

page.on('console', (m) => {
  if (m.type() === 'error') problems.push(`${route} CONSOLE ${m.text().slice(0, 200)}`);
});
page.on('pageerror', (e) => problems.push(`${route} PAGEERROR ${String(e).slice(0, 200)}`));
page.on('response', (r) => {
  const u = new URL(r.url());
  if (u.pathname.startsWith('/api') && r.status() >= 400)
    problems.push(`${route} HTTP ${r.status()} ${u.pathname}${u.search}`);
});

try {
  await page.goto('http://localhost:5173/masuk');
  await page.getByLabel('Nama pengguna').fill('admin');
  await page.getByLabel('Kata sandi').fill('SandiUjiUI123');
  await page.getByRole('button', { name: 'Masuk' }).click();
  await page.waitForURL('http://localhost:5173/');
} catch (e) {
  console.log('LOGIN GAGAL: ' + String(e).slice(0, 300));
  await browser.close();
  process.exit(1);
}

const seen = [];
for (const r of ROUTES) {
  route = r;
  await page.goto('http://localhost:5173' + r, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);
  const t = (await page.title()) || '';
  // count visible error-ish text
  const bad = await page.evaluate(() => {
    const txt = document.body.innerText || '';
    const marks = ['Terjadi kesalahan', 'Gagal memuat', 'Something went wrong', 'Cannot read'];
    return marks.filter((m) => txt.includes(m));
  });
  const empt = await page.evaluate(() => (document.body.innerText || '').trim().length);
  seen.push(`${r}\ttitle="${t}"\tchars=${empt}${bad.length ? '\tERRTEXT=' + bad.join(',') : ''}`);
}
console.log(seen.join('\n'));
console.log('---- problems (' + problems.length + ') ----');
console.log([...new Set(problems)].join('\n') || '(none)');
await browser.close();
