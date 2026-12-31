FROM node:24-bookworm-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS frontend
WORKDIR /web
COPY apps/web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ ./
ENV VITE_RCA_PRODUCTION=true
RUN npm run build

FROM python:3.15-slim-bookworm@sha256:d774b04182cb28e408cc2857045ca7de23fcd4e813e901ea7c7038c0f43c8017 AS deps
RUN pip install --no-cache-dir --timeout 120 uv==0.12.6
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN UV_HTTP_TIMEOUT=180 uv sync --locked --no-dev --no-install-project --no-cache

FROM python:3.15-slim-bookworm@sha256:d774b04182cb28e408cc2857045ca7de23fcd4e813e901ea7c7038c0f43c8017
WORKDIR /app
# The runtime uses the locked virtual environment and needs no package installer.
RUN /usr/local/bin/python -m pip uninstall --yes pip
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
COPY --from=deps /app/.venv .venv
COPY --from=frontend /web/dist apps/web/dist
COPY apps/api apps/api
COPY db db
COPY alembic.ini .
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","apps.api.main:app","--host","0.0.0.0","--no-proxy-headers","--no-access-log","--limit-concurrency","64"]
