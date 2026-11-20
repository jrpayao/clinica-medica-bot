FROM python:3.12-slim AS builder
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY pyproject.toml uv.lock* ./
RUN uv sync --frozen --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app

RUN useradd --system --uid 10001 --no-create-home medbot
COPY --from=builder --chown=medbot /app/.venv /app/.venv
COPY --chown=medbot app/ app/
COPY --chown=medbot alembic/ alembic/
COPY --chown=medbot alembic.ini .

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Sem root: um desvio na aplicação não vira acesso de administrador ao contêiner
USER medbot

EXPOSE 8000
# Vale para a API. Os contêineres do Celery worker/beat usam esta mesma imagem e não servem HTTP:
# neles, desligue o HEALTHCHECK (HEALTHCHECK NONE / healthcheck: disable no compose) ou troque o comando.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
CMD ["fastapi", "run", "app/main.py", "--port", "8000"]
