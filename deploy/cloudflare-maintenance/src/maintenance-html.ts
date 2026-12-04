/**
 * Template halaman pemeliharaan SIGAP Pasuruan (503 Service Unavailable).
 * Self-contained (tanpa aset eksternal) agar selalu tampil instan bahkan saat VPS mati total.
 */

export interface MaintenanceContent {
  title: string;
  subtitle: string;
  note: string;
  contact: string;
  reasonCode: string;
  retrySeconds: number;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function renderMaintenanceHtml(cfg: MaintenanceContent): string {
  const title = escapeHtml(cfg.title);
  const subtitle = escapeHtml(cfg.subtitle);
  const note = escapeHtml(cfg.note);
  const contact = escapeHtml(cfg.contact);
  const reason = escapeHtml(cfg.reasonCode);
  const retry = Math.max(10, Math.min(300, cfg.retrySeconds));

  return `<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="robots" content="noindex, nofollow" />
  <title>Pemeliharaan Layanan — ${title}</title>
  <style>
    :root {
      --bg: #f1f5f9;
      --card: #ffffff;
      --ink: #0f172a;
      --muted: #475569;
      --border: #e2e8f0;
      --accent: #0f4c81;
      --accent-soft: #e0f2fe;
      --warn: #b45309;
      --warn-soft: #fef3c7;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      padding: 24px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      color: var(--ink);
      background:
        radial-gradient(circle at 15% 15%, rgba(15, 76, 129, 0.08), transparent 45%),
        radial-gradient(circle at 85% 85%, rgba(14, 165, 233, 0.08), transparent 45%),
        var(--bg);
    }
    .card {
      width: 100%;
      max-width: 560px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 36px 32px;
      box-shadow: 0 20px 45px -20px rgba(15, 23, 42, 0.16);
    }
    .badge {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 6px 12px;
      border-radius: 999px;
      background: var(--warn-soft);
      color: var(--warn);
      font-size: 13px;
      font-weight: 600;
      margin-bottom: 18px;
    }
    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: #d97706;
      animation: pulse 1.6s infinite;
    }
    @keyframes pulse {
      0%, 100% { opacity: 1; transform: scale(1); }
      50% { opacity: 0.45; transform: scale(0.85); }
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 16px;
    }
    .emblem {
      width: 44px;
      height: 44px;
      border-radius: 12px;
      background: var(--accent);
      color: #fff;
      display: grid;
      place-items: center;
      flex-shrink: 0;
    }
    .brand h1 {
      margin: 0;
      font-size: 20px;
      line-height: 1.2;
      letter-spacing: -0.01em;
    }
    .brand p {
      margin: 2px 0 0;
      font-size: 13px;
      color: var(--muted);
    }
    h2 {
      margin: 14px 0 10px;
      font-size: 22px;
      line-height: 1.3;
      letter-spacing: -0.02em;
    }
    .desc {
      margin: 0 0 22px;
      font-size: 15px;
      line-height: 1.65;
      color: var(--muted);
    }
    .info {
      background: #f8fafc;
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
      font-size: 13.5px;
      color: var(--muted);
      display: grid;
      gap: 6px;
      margin-bottom: 24px;
    }
    .info strong { color: var(--ink); }
    .actions {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;
    }
    .btn {
      appearance: none;
      border: 0;
      border-radius: 10px;
      padding: 11px 18px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      background: var(--accent);
      color: #fff;
      transition: background 0.15s ease;
    }
    .btn:hover { background: #0b3a63; }
    .timer {
      font-size: 13px;
      color: var(--muted);
    }
    .foot {
      margin-top: 24px;
      padding-top: 16px;
      border-top: 1px solid var(--border);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
      font-size: 12px;
      color: #64748b;
    }
    code {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      background: #f1f5f9;
      padding: 2px 6px;
      border-radius: 6px;
    }
  </style>
</head>
<body>
  <main class="card" role="main">
    <div class="badge"><span class="dot"></span>Pemeliharaan Sementara</div>
    <div class="brand">
      <div class="emblem" aria-hidden="true">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
          <path d="M9 12l2 2 4-4"/>
        </svg>
      </div>
      <div>
        <h1>${title}</h1>
        <p>${subtitle}</p>
      </div>
    </div>

    <h2>Sistem sedang dipulihkan, mohon tunggu sebentar</h2>
    <p class="desc">${note}</p>

    <div class="info">
      <div><strong>Status:</strong> Menunggu koneksi server utama kembali aktif</div>
      <div><strong>Keamanan data:</strong> Basis data &amp; cadangan harian terlindungi penuh</div>
    </div>

    <div class="actions">
      <button class="btn" id="reloadBtn" type="button">Muat Ulang Sekarang</button>
      <span class="timer" id="timerText">Mengecek otomatis dalam ${retry} detik…</span>
    </div>

    <div class="foot">
      <span>${contact}</span>
      <span>Kode: <code>${reason}</code></span>
    </div>
  </main>

  <script>
    (function () {
      var sisa = ${retry};
      var el = document.getElementById('timerText');
      var btn = document.getElementById('reloadBtn');
      function cek() {
        fetch('/api/v1/healthz', { cache: 'no-store' })
          .then(function (r) { if (r.ok) window.location.reload(); })
          .catch(function () {});
      }
      btn.addEventListener('click', function () { window.location.reload(); });
      setInterval(function () {
        sisa -= 1;
        if (sisa <= 0) {
          el.textContent = 'Memeriksa status server…';
          cek();
          sisa = ${retry};
        } else {
          el.textContent = 'Mengecek otomatis dalam ' + sisa + ' detik…';
        }
      }, 1000);
    })();
  </script>
</body>
</html>`;
}
