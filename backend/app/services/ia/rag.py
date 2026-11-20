"""Servico RAG — Retrieval-Augmented Generation.

Gerencia collection Qdrant, ingestao de documentos e retrieval.

Isolamento por unidade: a collection e compartilhada, mas todo ponto leva `estabelecimento_id`
no payload e toda busca filtra por ele. O id do ponto tambem inclui a unidade, para o mesmo
`documento_id` em unidades diferentes nao se sobrescrever.
"""

import hashlib

import structlog
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from app.core.config import settings

log = structlog.get_logger(__name__)

COLLECTION_NAME = "protocolos_clinicos"
VECTOR_SIZE = 768  # nomic-embed-text (Ollama local)
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50


def get_qdrant_client() -> QdrantClient:
    """Cria e retorna QdrantClient configurado."""
    return QdrantClient(url=settings.qdrant_url)


def _garantir_indice_da_unidade(client: QdrantClient) -> None:
    """Indice do campo usado em todo filtro de busca (a unidade). Idempotente: criar de novo é inofensivo."""
    client.create_payload_index(
        collection_name=COLLECTION_NAME,
        field_name="estabelecimento_id",
        field_schema=PayloadSchemaType.INTEGER,
    )


def criar_collection_se_nao_existe(client: QdrantClient) -> None:
    """Cria a collection de protocolos se não existe e garante o índice de `estabelecimento_id`.

    Collection criada antes do isolamento por unidade não tinha o índice: ele é criado também quando a
    collection já existe. Pontos antigos sem `estabelecimento_id` não aparecem em nenhuma busca (o filtro
    exige a unidade); para recuperá-los, reindexe os documentos (reenvie-os pela ingestão do RAG).
    """
    if client.collection_exists(COLLECTION_NAME):
        _garantir_indice_da_unidade(client)
        log.info("qdrant_collection_existe", collection=COLLECTION_NAME)
        return

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(
            size=VECTOR_SIZE,
            distance=Distance.COSINE,
        ),
    )
    _garantir_indice_da_unidade(client)
    log.info("qdrant_collection_criada", collection=COLLECTION_NAME)


def health_check_qdrant(client: QdrantClient) -> dict:
    """Verifica saude do Qdrant e da collection."""
    try:
        exists = client.collection_exists(COLLECTION_NAME)
        return {
            "status": "ok",
            "collection": COLLECTION_NAME,
            "exists": exists,
        }
    except Exception as e:
        # O detalhe (host, porta) fica no log; a resposta nao revela a infraestrutura.
        log.error("qdrant_health_check_falhou", erro=str(e))
        return {"status": "erro"}


def chunk_texto(texto: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Divide texto em chunks com overlap.

    Args:
        texto: Texto completo do documento.
        chunk_size: Tamanho maximo de cada chunk em caracteres.
        overlap: Sobreposicao entre chunks consecutivos.

    Returns:
        Lista de chunks de texto.
    """
    if not texto or not texto.strip():
        return []

    chunks = []
    inicio = 0
    while inicio < len(texto):
        fim = inicio + chunk_size
        chunk = texto[inicio:fim].strip()
        if chunk:
            chunks.append(chunk)
        inicio += chunk_size - overlap

    return chunks


def _id_do_ponto(estabelecimento_id: int, documento_id: str, indice: int) -> int:
    """Id estavel (o hash() do Python muda a cada processo) e distinto por unidade; int64 positivo."""
    resumo = hashlib.sha256(f"{estabelecimento_id}:{documento_id}:{indice}".encode()).digest()
    return int.from_bytes(resumo[:8], "big") & 0x7FFFFFFFFFFFFFFF


async def indexar_documento(
    client: QdrantClient,
    embeddings_fn,
    documento_id: str,
    titulo: str,
    texto: str,
    *,
    estabelecimento_id: int,
) -> int:
    """Faz chunking, embedding e indexacao de um documento no Qdrant.

    Args:
        client: QdrantClient configurado.
        embeddings_fn: Funcao async que recebe lista de textos e retorna embeddings.
        documento_id: ID unico do documento.
        titulo: Titulo do documento.
        texto: Texto completo do documento.
        estabelecimento_id: Unidade dona do documento (gravada no payload).

    Returns:
        Numero de chunks indexados.
    """
    chunks = chunk_texto(texto)
    if not chunks:
        return 0

    # Gerar embeddings
    vectors = await embeddings_fn(chunks)

    # Criar pontos para o Qdrant
    points = []
    for i, (chunk, vector) in enumerate(zip(chunks, vectors)):
        point_id = _id_do_ponto(estabelecimento_id, documento_id, i)
        points.append(
            PointStruct(
                id=point_id,
                vector=vector,
                payload={
                    "estabelecimento_id": estabelecimento_id,
                    "documento_id": documento_id,
                    "titulo": titulo,
                    "chunk_index": i,
                    "texto": chunk,
                },
            )
        )

    client.upsert(collection_name=COLLECTION_NAME, points=points)

    log.info(
        "documento_indexado",
        documento_id=documento_id,
        titulo=titulo,
        chunks=len(chunks),
    )
    return len(chunks)


async def buscar_contexto(
    client: QdrantClient,
    embeddings_fn,
    query: str,
    *,
    estabelecimento_id: int,
    top_k: int = 3,
    score_threshold: float = 0.7,
) -> list[dict]:
    """Busca chunks relevantes no Qdrant para uma query.

    Args:
        client: QdrantClient configurado.
        embeddings_fn: Funcao async que recebe lista de textos e retorna embeddings.
        query: Texto da busca.
        estabelecimento_id: So devolve documentos desta unidade.
        top_k: Numero maximo de resultados.
        score_threshold: Score minimo para considerar relevante.

    Returns:
        Lista de dicts com texto e metadata dos chunks relevantes.
    """
    query_vector = (await embeddings_fn([query]))[0]

    results = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        query_filter=Filter(
            must=[FieldCondition(key="estabelecimento_id", match=MatchValue(value=estabelecimento_id))]
        ),
        limit=top_k,
        score_threshold=score_threshold,
    )

    contextos = []
    for point in results.points:
        contextos.append({
            "texto": point.payload.get("texto", ""),
            "titulo": point.payload.get("titulo", ""),
            "documento_id": point.payload.get("documento_id", ""),
            "score": point.score,
        })

    log.info(
        "rag_busca",
        query_len=len(query),
        resultados=len(contextos),
    )
    return contextos
