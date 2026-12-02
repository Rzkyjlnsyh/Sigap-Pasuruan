import { chromium } from 'playwright';
import fs from 'fs';

async function main() {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  
  const SHOT = '../shots-ui';
  
  // 1. Login page
  await page.goto('http://localhost:5173/masuk');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-01-login.png', fullPage: true });
  console.log('1. Login page captured');
  
  // 2. Login
  await page.getByLabel('Nama pengguna').fill('admin');
  await page.getByLabel('Kata sandi').fill('SandiUjiUI123');
  await page.getByRole('button', { name: 'Masuk' }).click();
  await page.waitForURL('http://localhost:5173/');
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(2000);
  
  // 3. Ruang Kendali
  await page.screenshot({ path: SHOT + '/preview-02-ruang-kendali.png', fullPage: true });
  console.log('2. Ruang Kendali captured');
  
  // 4. Pantauan Berita
  await page.goto('http://localhost:5173/berita');
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1000);
  await page.screenshot({ path: SHOT + '/preview-03-berita.png', fullPage: true });
  console.log('3. Pantauan Berita captured');
  
  // 5. Isu
  await page.goto('http://localhost:5173/isu');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-04-isu.png', fullPage: true });
  console.log('4. Isu captured');
  
  // 6. Peringatan
  await page.goto('http://localhost:5173/peringatan');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-05-peringatan.png', fullPage: true });
  console.log('5. Peringatan captured');
  
  // 7. Peta
  await page.goto('http://localhost:5173/peta');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-06-peta.png', fullPage: true });
  console.log('6. Peta captured');
  
  // 8. Pantauan Sosmed
  await page.goto('http://localhost:5173/sosmed');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-07-sosmed.png', fullPage: true });
  console.log('7. Pantauan Sosmed captured');
  
  // 9. Kinerja OPD
  await page.goto('http://localhost:5173/opd');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-08-opd.png', fullPage: true });
  console.log('8. Kinerja OPD captured');
  
  // 10. Laporan
  await page.goto('http://localhost:5173/laporan');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-09-laporan.png', fullPage: true });
  console.log('9. Laporan captured');
  
  // 11. Sumber
  await page.goto('http://localhost:5173/sumber');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-10-sumber.png', fullPage: true });
  console.log('10. Sumber captured');
  
  // 12. Kata Kunci & Akun
  await page.goto('http://localhost:5173/kelola');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-11-kelola.png', fullPage: true });
  console.log('11. Kata Kunci & Akun captured');
  
  // 13. Pengaturan
  await page.goto('http://localhost:5173/pengaturan');
  await page.waitForLoadState('networkidle');
  await page.screenshot({ path: SHOT + '/preview-12-pengaturan.png', fullPage: true });
  console.log('12. Pengaturan captured');
  
  // 14. Tinjauan Analis
  await page.goto('http://localhost:5173/berita');
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1000);
  const row = page.locator('table tbody tr').first();
  if (await row.count() > 0) {
    await row.click();
    await page.waitForTimeout(1000);
    await page.screenshot({ path: SHOT + '/preview-13-tinjauan-analis.png', fullPage: true });
    console.log('13. Tinjauan Analis captured');
  }
  
  await browser.close();
  console.log('\n✅ Semua screenshot selesai!');
}

main().catch(e => { console.error(e); process.exit(1); });