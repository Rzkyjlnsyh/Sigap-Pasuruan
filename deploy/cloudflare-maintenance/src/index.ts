/**
 * Cloudflare Worker — Failover & Halaman Pemeliharaan SIGAP Pasuruan.
 *
 * Meneruskan seluruh permintaan ke VPS origin secara streaming (tanpa buffering body).
 * Bila VPS/datacenter mati, timeout, atau membalas 502/503/504/52x, otomatis menampilkan
 * halaman pemeliharaan resmi (HTML) atau respons JSON 503 terstruktur untuk endpoint /api/*.
 */

import { renderMaintenanceHtml } from "./maintenance-html";

const ORIGIN_DOWN_STATUSES = new Set([502, 503, 504, 520, 521, 522, 523, 524, 525, 526, 530]);
const DEFAULT_TIMEOUT_MS = 9000;
const RETRY_AFTER_SECONDS = 30;

const SECURITY_HEADERS: Record<string, string> = {
  "Cache-Control": "no-store, no-cache, must-revalidate",
  "Retry-After": String(RETRY_AFTER_SECONDS),
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Referrer-Policy": "same-origin",
  "Content-Security-Policy":
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'",
};

function wantsJson(request: Request, url: URL): boolean {
  if (url.pathname.startsWith("/api/")) return true;
  const accept = request.headers.get("accept") || "";
  return accept.includes("application/json") && !accept.includes("text/html");
}

function maintenanceResponse(request: Request, env: Env, reasonCode: string): Response {
  const url = new URL(request.url);

  if (wantsJson(request, url)) {
    return new Response(
      JSON.stringify({
        galat: "Layanan sedang dalam pemeliharaan sementara. Silakan coba beberapa saat lagi.",
        status: "maintenance",
        kode: reasonCode,
        coba_lagi_detik: RETRY_AFTER_SECONDS,
      }),
      {
        status: 503,
        headers: {
          ...SECURITY_HEADERS,
          "Content-Type": "application/json; charset=utf-8",
        },
      }
    );
  }

  const html = renderMaintenanceHtml({
    title: env.APP_TITLE || "SIGAP Pasuruan",
    subtitle: env.APP_SUBTITLE || "Sistem Informasi Geospasial & Pemantauan Isu Publik",
    note:
      env.ESTIMATED_NOTE ||
      "Layanan sedang mengalami pemeliharaan infrastruktur server. Seluruh data Anda tetap aman.",
    contact: env.SUPPORT_CONTACT || "Tim Pengelola SIGAP",
    reasonCode,
    retrySeconds: RETRY_AFTER_SECONDS,
  });

  return new Response(html, {
    status: 503,
    headers: {
      ...SECURITY_HEADERS,
      "Content-Type": "text/html; charset=utf-8",
    },
  });
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    // Mode pemeliharaan manual 1-klik lewat variabel lingkungan Cloudflare
    if ((env.MAINTENANCE_MODE || "").toLowerCase() === "true") {
      console.log(JSON.stringify({ event: "maintenance_manual", path: url.pathname }));
      return maintenanceResponse(request, env, "MAINT-MANUAL");
    }

    const parsedTimeout = Number.parseInt(env.ORIGIN_TIMEOUT_MS || "", 10);
    const timeoutMs =
      Number.isFinite(parsedTimeout) && parsedTimeout >= 2000 && parsedTimeout <= 25000
        ? parsedTimeout
        : DEFAULT_TIMEOUT_MS;

    try {
      const originResponse = await fetch(request, {
        signal: AbortSignal.timeout(timeoutMs),
      });

      if (ORIGIN_DOWN_STATUSES.has(originResponse.status)) {
        // Lepas body origin yang gagal agar tidak membocorkan koneksi
        await originResponse.body?.cancel();
        console.warn(
          JSON.stringify({
            event: "origin_error_failover",
            status: originResponse.status,
            path: url.pathname,
          })
        );
        return maintenanceResponse(request, env, `ORIGIN-${originResponse.status}`);
      }

      return originResponse;
    } catch (err) {
      const reason = err instanceof Error ? err.name : "ORIGIN_UNREACHABLE";
      console.error(
        JSON.stringify({
          event: "origin_unreachable_failover",
          reason,
          path: url.pathname,
        })
      );
      return maintenanceResponse(request, env, "ORIGIN-TIMEOUT");
    }
  },
} satisfies ExportedHandler<Env>;
