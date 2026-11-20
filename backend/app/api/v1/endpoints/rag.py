"""Endpoints RAG — ingestao de documentos e health check.

POST /v1/rag/documentos — ingerir documento (texto ou PDF), restrito a admin e a unidade do token
GET /v1/rag/health — health check do Qdrant (admin)
"""

from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Form, status

from app.api.v1.dependencies import require_estabelecimento, require_role
from app.core.config import settings
from app.services.ia.rag import (
    criar_collection_se_nao_existe,
    get_qdrant_client,
    health_check_qdrant,
    indexar_documento,
)

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/rag", tags=["RAG"])

_ADMIN = ("ADMIN_GLOBAL", "ADMIN_ESTABELECIMENTO")


async def _gerar_embeddings(textos: list[str]) -> list[list[float]]:
    """Gera embeddings via Ollama (modelo e URL vêm das configurações)."""
    from langchain_ollama import OllamaEmbeddings

    embeddings = OllamaEmbeddings(
        model=settings.model_embed,
        base_url=settings.ollama_base_url,
    )
    return await embeddings.aembed_documents(textos)


@router.post(
    "/documentos",
    status_code=status.HTTP_201_CREATED,
    summary="Ingerir documento para RAG",
    dependencies=[Depends(require_role(*_ADMIN))],
)
async def ingerir_documento(
    estabelecimento_id: Annotated[int, Depends(require_estabelecimento)],
    titulo: str = Form(...),
    documento_id: str = Form(...),
    texto: str = Form(...),
) -> dict:
    """Ingere documento de texto para indexacao no Qdrant.

    Requer role ADMIN. O documento fica restrito a unidade do token
    (ADMIN_GLOBAL escolhe a unidade pelo header X-Estabelecimento-ID).
    """
    client = get_qdrant_client()
    criar_collection_se_nao_existe(client)

    num_chunks = await indexar_documento(
        client=client,
        embeddings_fn=_gerar_embeddings,
        documento_id=documento_id,
        titulo=titulo,
        texto=texto,
        estabelecimento_id=estabelecimento_id,
    )

    return {
        "documento_id": documento_id,
        "titulo": titulo,
        "chunks_indexados": num_chunks,
    }


@router.get(
    "/health",
    summary="Health check do Qdrant",
    dependencies=[Depends(require_role(*_ADMIN))],
)
async def rag_health() -> dict:
    """Verifica saude do Qdrant e da collection (sem detalhes internos na resposta)."""
    client = get_qdrant_client()
    return health_check_qdrant(client)
