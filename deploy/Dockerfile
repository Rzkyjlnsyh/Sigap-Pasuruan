FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# WeasyPrint butuh pango/cairo; curl untuk healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 libffi8 \
        curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /srv

COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN pip install --no-cache-dir \
    "fastapi>=0.115" "uvicorn[standard]>=0.32" "sqlalchemy>=2.0.36" alembic \
    "pydantic>=2.9" "pydantic-settings>=2.6" "httpx>=0.28" "feedparser>=6.0.11" \
    "beautifulsoup4>=4.12.3" lxml "openpyxl>=3.1.5" "apscheduler>=3.11,<4" \
    python-multipart weasyprint psycopg2-binary

# frontend build disalin ke frontend/dist (dibangun terpisah atau via docker-compose build arg)
COPY frontend/dist ./frontend/dist

RUN useradd --system --create-home sigap && chown -R sigap:sigap /srv
USER sigap

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/v1/healthz || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
