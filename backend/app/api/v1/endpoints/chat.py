"""Endpoints de chat: WebSocket + REST + Webhook WhatsApp.

WS   /v1/chat/ws/{token}         — comunicacao em tempo real
POST /v1/chat/sessao             — criar nova sessao (auth opcional; estabelecimento_id via JWT ou body)
POST /v1/chat/encerrar           — encerrar sessao
POST /v1/chat/webhook/whatsapp   — webhook Evolution API (WhatsApp)
"""

import hmac
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies import (
    get_estabelecimento_id_chat,
    validar_licenca_do_estabelecimento,
)
from app.core.config import PLANO_QUOTAS, settings
from app.core.ip import ip_do_cliente
from app.core.database import AsyncSessionLocal, get_db
from app.core.redis import get_redis_client  # noqa: E402
from app.models.estabelecimento import EstabelecimentoSaude
from app.services.ia import limites_chat
from app.services.ia.chat_service import ChatService
from app.services.ia.robustez import FALLBACK_MESSAGE
from app.services.mensageria import mascarar_telefone
from app.services.whatsapp.factory import get_whatsapp_provider
from app.services.whatsapp_respostas import tratar_resposta_pendente

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/chat", tags=["Chat"])

# Router separado para WebSocket (sem HTTPBearer dependency — incompatível com WS)
ws_router = APIRouter(tags=["Chat"])


class CriarSessaoRequest(BaseModel):
    canal: str = "PORTAL"
    estabelecimento_id: int | None = None


class CriarSessaoResponse(BaseModel):
    session_token: str


class EncerrarSessaoRequest(BaseModel):
    session_token: str
    status: str = "ENCERRADA"


@router.post(
    "/sessao",
    response_model=CriarSessaoResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Criar sessao de chat",
)
async def criar_sessao(
    request: Request,
    dados: CriarSessaoRequest,
    db: AsyncSession = Depends(get_db),
    est_id_token: Annotated[int | None, Depends(get_estabelecimento_id_chat)] = None,
) -> CriarSessaoResponse:
    # Prioridade: JWT token > body > None
    estabelecimento_id = est_id_token or dados.estabelecimento_id
    if not estabelecimento_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="estabelecimento_id é obrigatório (informe no body ou autentique-se)",
        )
    redis = get_redis_client()
    # Limite por IP: sessao e anonima e cada uma grava no banco e no Redis
    ip = ip_do_cliente(request) or "desconhecido"
    if await limites_chat.sessoes_excedidas(redis, ip):
        log.warning("chat_limite_sessoes_ip", ip=ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas conversas iniciadas deste endereço. Tente novamente mais tarde.",
            headers={"Retry-After": "3600"},
        )
    await validar_licenca_do_estabelecimento(db, estabelecimento_id)
    service = ChatService(db, redis)
    token = await service.criar_sessao(canal=dados.canal, estabelecimento_id=estabelecimento_id)
    return CriarSessaoResponse(session_token=token)


@router.post(
    "/encerrar",
    status_code=status.HTTP_200_OK,
    summary="Encerrar sessao de chat",
)
async def encerrar_sessao(
    dados: EncerrarSessaoRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    redis = get_redis_client()
    service = ChatService(db, redis)
    await service.encerrar_sessao(dados.session_token, status=dados.status)
    return {"mensagem": "Sessao encerrada com sucesso"}


@ws_router.websocket("/chat/ws/{session_token}")
async def websocket_chat(
    websocket: WebSocket,
    session_token: str,
) -> None:
    """WebSocket para chat em tempo real.

    Fluxo:
    1. Cliente conecta com session_token
    2. Cliente envia JSON: {"mensagem": "texto"}
    3. Servidor responde JSON: {"resposta": "...", "sessao_expirada": false, ...}
    4. Se sessao expirada, servidor avisa e fecha
    """
    await websocket.accept()

    redis = get_redis_client()

    try:
        async with AsyncSessionLocal() as db:
            while True:
                data = await websocket.receive_json()
                mensagem = data.get("mensagem", "")
                confirmar_slot_id = data.get("confirmar_slot_id")

                if not mensagem and confirmar_slot_id is None:
                    await websocket.send_json({"erro": "Mensagem vazia"})
                    continue

                service = ChatService(db=db, redis=redis)

                msg_efetiva = mensagem if mensagem else f"confirmar:{confirmar_slot_id}"
                try:
                    resultado = await service.processar_mensagem(
                        session_token=session_token,
                        mensagem=msg_efetiva,
                    )
                    await db.commit()
                except Exception as e:
                    # Falha do modelo de IA (ou de infra) não pode encerrar a conversa:
                    # o paciente é avisado e pode tentar de novo na mesma sessão.
                    log.error(
                        "chat_falha_processamento",
                        token=session_token[:8] + "...",
                        erro=str(e),
                    )
                    await db.rollback()
                    resultado = {
                        "resposta": FALLBACK_MESSAGE,
                        "fallback": True,
                        "emergencia": False,
                        "sessao_expirada": False,
                    }

                await websocket.send_json(resultado)

                if resultado.get("sessao_expirada"):
                    await websocket.close(code=1000, reason="Sessao expirada")
                    break

    except WebSocketDisconnect:
        log.info(
            "websocket_desconectado",
            token=session_token[:8] + "...",
        )
    except Exception as e:
        log.error(
            "websocket_erro",
            token=session_token[:8] + "...",
            erro=str(e),
        )
        await websocket.close(code=1011, reason="Erro interno")


DEDUP_WEBHOOK_TTL = 24 * 3600  # o provedor reenvia o mesmo evento em falhas; 24h cobre as tentativas


def _webhook_autorizado(recebido: str | None) -> bool:
    """Compara o header X-Webhook-Token com o segredo configurado, em tempo constante.

    Sem segredo configurado só se aceita em DEBUG (desenvolvimento local); em produção, tudo é rejeitado.
    """
    segredo = settings.whatsapp_webhook_token
    if not segredo:
        return settings.debug
    return hmac.compare_digest((recebido or "").encode(), segredo.encode())


@router.post(
    "/webhook/whatsapp",
    status_code=status.HTTP_200_OK,
    summary="Webhook do provedor de WhatsApp",
)
async def webhook_whatsapp(
    request: Request,
    db: AsyncSession = Depends(get_db),
    x_webhook_token: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Recebe mensagens do WhatsApp via Evolution API.

    Fluxo:
    1. Autenticar pelo header X-Webhook-Token (segredo compartilhado)
    2. Resolver a unidade pela instância do provedor; validar licença e plano (feature whatsapp)
    3. Descartar mensagem já processada (dedup por id)
    4. Tratar resposta a pergunta em aberto da unidade, ou processar pelo ChatService
    5. Enviar a resposta pela instância da unidade
    """
    if not _webhook_autorizado(x_webhook_token):
        log.warning("whatsapp_webhook_nao_autorizado")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook não autorizado")

    payload = await request.json()
    provedor = get_whatsapp_provider()

    msg_data = provedor.extrair_mensagem(payload)
    if not msg_data:
        return {"status": "ignorado"}

    instancia = payload.get("instance") if isinstance(payload, dict) else None
    estabelecimento_id = await _unidade_da_instancia(db, instancia)
    if estabelecimento_id is None:
        log.warning("whatsapp_instancia_desconhecida", instancia=str(instancia)[:50])
        return {"status": "ignorado"}

    if not await _unidade_atende_whatsapp(db, estabelecimento_id):
        return {"status": "recusado"}

    telefone = msg_data["telefone"]
    mensagem = msg_data["mensagem"]
    redis = get_redis_client()

    chave_dedup = None
    if msg_data.get("message_id"):
        chave_dedup = f"wa:msg:{estabelecimento_id}:{msg_data['message_id']}"
        if not await redis.set(chave_dedup, "1", ex=DEDUP_WEBHOOK_TTL, nx=True):
            log.info("whatsapp_mensagem_duplicada", telefone=mascarar_telefone(telefone))
            return {"status": "duplicado"}

    resposta_enviada: list[bool] = []
    try:
        await _processar_mensagem_whatsapp(
            db, redis, provedor, instancia, estabelecimento_id, telefone, mensagem, resposta_enviada
        )
    except Exception:
        # Falhou antes de responder: libera o id para o provedor poder reenviar.
        # Se a resposta ja saiu, a chave fica: reprocessar mandaria a resposta duas vezes.
        if chave_dedup and not resposta_enviada:
            await redis.delete(chave_dedup)
        raise
    return {"status": "processado"}


async def _unidade_da_instancia(db: AsyncSession, instancia: str | None) -> int | None:
    if not instancia or not isinstance(instancia, str):
        return None
    return (
        await db.execute(
            select(EstabelecimentoSaude.id).where(
                EstabelecimentoSaude.whatsapp_instance == instancia,
                EstabelecimentoSaude.ativo == True,  # noqa: E712
            )
        )
    ).scalar_one_or_none()


async def _unidade_atende_whatsapp(db: AsyncSession, estabelecimento_id: int) -> bool:
    """Licença válida e plano com a feature WhatsApp; senão a mensagem é descartada (200 para o provedor não reenviar)."""
    try:
        licenca = await validar_licenca_do_estabelecimento(db, estabelecimento_id)
    except HTTPException as erro:
        log.warning("whatsapp_unidade_sem_licenca", unidade=estabelecimento_id, motivo=erro.status_code)
        return False
    if not PLANO_QUOTAS.get(licenca.plano, {}).get("whatsapp", False):
        log.warning("whatsapp_plano_sem_whatsapp", unidade=estabelecimento_id, plano=licenca.plano)
        return False
    return True


async def _processar_mensagem_whatsapp(
    db: AsyncSession,
    redis,
    provedor,
    instancia: str,
    estabelecimento_id: int,
    telefone: str,
    mensagem: str,
    resposta_enviada: list[bool],
) -> None:
    # Resposta a uma pergunta que o sistema fez (fila de espera, reagendamento, avaliação)
    resposta_pendente = await tratar_resposta_pendente(db, redis, telefone, mensagem, estabelecimento_id)
    if resposta_pendente is not None:
        await db.commit()
        await provedor.enviar_mensagem(telefone, resposta_pendente, instancia=instancia)
        resposta_enviada.append(True)
        log.info("whatsapp_resposta_pendente_tratada", telefone=mascarar_telefone(telefone))
        return

    service = ChatService(db, redis)

    # Uma conversa por (unidade, telefone): o mesmo número pode falar com unidades diferentes
    session_key = f"chat:whatsapp:{estabelecimento_id}:{telefone}"
    session_token = await redis.get(session_key)

    if not session_token:
        session_token = await service.criar_sessao(canal="WHATSAPP", estabelecimento_id=estabelecimento_id)
        await redis.set(session_key, session_token, ex=1800)

    resultado = await service.processar_mensagem(session_token=session_token, mensagem=mensagem)

    if resultado.get("resposta"):
        await provedor.enviar_mensagem(telefone, resultado["resposta"], instancia=instancia)
        resposta_enviada.append(True)

    log.info("whatsapp_webhook_processado", telefone=mascarar_telefone(telefone), unidade=estabelecimento_id)
