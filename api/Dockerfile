# syntax=docker/dockerfile:1

# --- build: resolve and install dependencies with uv (locked) ------------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# --- runtime: slim image, non-root -------------------------------------------------
FROM python:3.12-slim
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build --chown=app:app /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=8000
USER app
EXPOSE 8000

# Every route is authenticated, health included: the check sends HEALTHCHECK_KEY.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import os,sys,urllib.request as u; r=u.Request('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/v1/admin/health', headers={'Authorization':'Bearer '+os.environ.get('HEALTHCHECK_KEY','')}); sys.exit(0 if u.urlopen(r, timeout=4).status == 200 else 1)"]

# One worker: call state lives in-process (see the build description for scaling).
CMD ["sh", "-c", "exec uvicorn carrier_api.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
