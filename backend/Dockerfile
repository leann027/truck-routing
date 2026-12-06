# Built from the repository root: the React build goes into the Django image.
FROM node:24-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Precompressed copies: WhiteNoise sends the .gz to browsers that accept it
RUN npm run build && find dist -type f \( -name '*.js' -o -name '*.css' -o -name '*.html' \) -exec gzip -k -9 {} +

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

# Dependencies first, so a code change does not reinstall them
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

RUN useradd --create-home app
COPY --chown=app:app backend/ .
COPY --chown=app:app --from=frontend /frontend/dist ./frontend_dist
USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')" || exit 1

# Gunicorn binds to 0.0.0.0:$PORT on its own; 2 workers fit the server's 2 cores
CMD ["gunicorn", "--workers", "2", "config.wsgi"]
