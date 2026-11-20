from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx
import structlog
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core import erros, metricas
from app.core.config import settings, validar_configuracao
from app.core.logging import setup_logging
from app.services.whatsapp.factory import get_whatsapp_provider

log = structlog.get_logger(__name__)


def _obter_tags_url_ollama(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    if normalized.endswith("/v1"):
        normalized = normalized[:-3]
    return f"{normalized}/api/tags"


async def validar_modelos_ollama() -> dict[str, object]:
    """Valida modelos configurados quando usando endpoint local do Ollama.

    Nao interrompe startup: apenas loga alertas operacionais.
    """
    if "localhost:11434" not in settings.openrouter_base_url:
        return {"status": "skipped", "missing": []}

    modelos_requeridos = {
        settings.model_economico,
        settings.model_medico,
        settings.model_premium,
        settings.model_rag,
    }
    tags_url = _obter_tags_url_ollama(settings.openrouter_base_url)

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(tags_url)
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:
        log.warning(
            "ollama_validacao_indisponivel",
            erro=str(exc),
            tags_url=tags_url,
        )
        return {"status": "unavailable", "missing": sorted(modelos_requeridos)}

    modelos_disponiveis = {
        item.get("name")
        for item in payload.get("models", [])
        if isinstance(item, dict) and item.get("name")
    }
    modelos_faltando = sorted(modelos_requeridos - modelos_disponiveis)

    if modelos_faltando:
        log.warning(
            "ollama_modelos_ausentes",
            modelos_faltando=modelos_faltando,
            comando_pull="ollama pull <modelo>",
        )
        return {"status": "missing", "missing": modelos_faltando}

    log.info(
        "ollama_modelos_ok",
        quantidade_modelos=len(modelos_requeridos),
    )
    return {"status": "ok", "missing": []}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Startup e shutdown do app — NUNCA usar @app.on_event (deprecated)."""
    setup_logging(debug=settings.debug)
    validar_configuracao(settings)
    log.info("medbot_api_starting", debug=settings.debug)
    get_whatsapp_provider()  # WHATSAPP_PROVIDER inválido derruba o startup
    await validar_modelos_ollama()
    yield
    log.info("medbot_api_shutting_down")


def origens_permitidas() -> list[str]:
    """Portal e painel, mais o servidor de vídeo: o Jitsi busca do navegador a marca da sala (T158)."""
    from urllib.parse import urlparse

    origens = list(settings.allowed_origins)
    jitsi = urlparse(settings.jitsi_base_url)
    if jitsi.scheme and jitsi.netloc:
        origens.append(f"{jitsi.scheme}://{jitsi.netloc}")
    return origens


# Erros vão ao GlitchTip quando SENTRY_DSN está definido (sem dados pessoais: app/core/erros.py)
erros.iniciar("api")

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origens_permitidas(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/v1")
metricas.instalar(app)


@app.get("/health", tags=["Health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["Health"])
async def health_ready() -> JSONResponse:
    """Prontidao: banco e Redis precisam responder (503 se nao); Qdrant e so informativo."""
    from sqlalchemy import text

    from app.core.database import AsyncSessionLocal
    from app.core.redis import get_redis_client

    componentes: dict[str, str] = {}
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
        componentes["database"] = "ok"
    except Exception as e:
        log.warning("health_database_falhou", erro=type(e).__name__)
        componentes["database"] = "falha"
    try:
        await get_redis_client().ping()
        componentes["redis"] = "ok"
    except Exception as e:
        log.warning("health_redis_falhou", erro=type(e).__name__)
        componentes["redis"] = "falha"
    try:
        async with httpx.AsyncClient(timeout=2.0) as http:
            r = await http.get(f"{settings.qdrant_url}/readyz")
        componentes["qdrant"] = "ok" if r.status_code == 200 else "falha"
    except Exception as e:
        log.warning("health_qdrant_falhou", erro=type(e).__name__)
        componentes["qdrant"] = "falha"
    pronto = componentes["database"] == "ok" and componentes["redis"] == "ok"
    return JSONResponse(
        {"status": "ok" if pronto else "indisponivel", "componentes": componentes},
        status_code=200 if pronto else 503,
    )
