FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

# Dependencies first, so a code change does not reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

RUN useradd --create-home app
COPY --chown=app:app . .
USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s \
  CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')" || exit 1

# Gunicorn binds to 0.0.0.0:$PORT on its own; 2 workers fit the server's 2 cores
CMD ["gunicorn", "--workers", "2", "config.wsgi"]
