"""Aplikasi utama SIGAP — FastAPI (API JSON + SPA statis + scheduler)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.core.audit import RateLimitMiddleware, SecurityHeadersMiddleware, TrustedHostMiddleware
from app.db import get_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
log = logging.getLogger("sigap")

FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    st = get_settings()
    galat = st.validate_production()
    if galat:
        raise RuntimeError("Konfigurasi produksi tidak lengkap: " + "; ".join(galat))
    db = get_db()
    app.state.db_session_factory = db.session_factory
    from app.models import Base

    Base.metadata.create_all(db.engine)   # skema langsung siap; Alembic untuk kontrol versi penuh
    from app.db import session
    from app.seed.seed import jalankan as seed

    s = session()
    try:
        seed(s)
    finally:
        s.close()
    if st.scheduler_enabled:
        from app.scheduler import mulai_scheduler

        mulai_scheduler()
        log.info("scheduler aktif")
    yield
    log.info("sigap berhenti")


def buat_app() -> FastAPI:
    st = get_settings()
    app = FastAPI(
        title="SIGAP Pasuruan API",
        version="2.0.0",
        description="Ruang Kendali Isu Publik — Pemerintah Kabupaten Pasuruan",
        docs_url="/api/docs" if not st.is_prod else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if not st.is_prod else None,
        lifespan=lifespan,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(TrustedHostMiddleware, hosts=st.hosts or None)

    # handler galat konsisten — tidak membocorkan stack trace (OWASP A10:2025)
    @app.exception_handler(HTTPException)
    async def _http_exc(request: Request, exc: HTTPException):
        return JSONResponse({"galat": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def _validasi(request: Request, exc: RequestValidationError):
        detail = "; ".join(f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()[:5])
        return JSONResponse({"galat": f"Data tidak sah: {detail}"}, status_code=422)

    @app.exception_handler(Exception)
    async def _umum(request: Request, exc: Exception):
        log.exception("galat tak tertangani: %s %s", request.method, request.url.path)
        return JSONResponse({"galat": "Kesalahan server internal."}, status_code=500)

    from app.api import admin, auth, dashboard, kelola, mesin, ops, pemilik

    for r in (auth.router, dashboard.router, kelola.router, ops.router, admin.router, mesin.router, pemilik.router):
        app.include_router(r)

    @app.get("/api/v1/healthz", tags=["meta"])
    def healthz():
        return {"status": "ok"}

    # catch-all SPA di bawah menyajikan HTML 200 untuk path apa pun — API tak dikenal harus JSON 404
    @app.api_route("/api/{jalur:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    async def api_tak_dikenal(jalur: str):
        return JSONResponse({"galat": "Endpoint API tidak ditemukan."}, status_code=404)

    # SPA statis (build React) — tanpa CDN, semua aset dibundel
    if FRONTEND_DIST.exists():
        # mapping MIME eksplisit: registry Windows kadang tidak punya .woff2 (tersaji text/plain)
        import mimetypes

        for ekstensi, jenis in (
            (".woff2", "font/woff2"), (".woff", "font/woff"), (".js", "text/javascript"),
            (".css", "text/css"), (".svg", "image/svg+xml"), (".json", "application/json"),
        ):
            mimetypes.add_type(jenis, ekstensi)
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{jalur:path}", include_in_schema=False)
        def spa(jalur: str):
            f = (FRONTEND_DIST / jalur).resolve()
            if jalur and f.is_file() and str(f).startswith(str(FRONTEND_DIST)):
                return FileResponse(f)
            return FileResponse(FRONTEND_DIST / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        def root():
            return JSONResponse({
                "nama": "SIGAP Pasuruan API",
                "catatan": "frontend belum dibangun (npm run build di folder frontend/)",
                "dokumentasi": "/api/docs" if not st.is_prod else "nonaktif di produksi",
            })

    return app


app = buat_app()
