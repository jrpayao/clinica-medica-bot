"""Endpoint publico para acoes via link tokenizado.

GET /v1/acoes/{token} — mostra a acao (sem executar); POST /v1/acoes/{token} — executa
"""

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.atendimento import AtendimentoStatus, MotivoCancelamento
from app.services.agenda_service import (
    AgendaService,
    ConsultaJaCanceladaError,
    ConsultaJaRealizadaError,
    ConsultaNaoEncontradaError,
)
from app.services.link_tokenizado import (
    TokenAcaoExpiradoError,
    TokenAcaoInvalidoError,
    validar_token_acao,
)

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/acoes", tags=["Ações"])


def _decodificar(token: str) -> dict:
    try:
        return validar_token_acao(token)
    except TokenAcaoExpiradoError:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Link expirado. Solicite um novo link.")
    except TokenAcaoInvalidoError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Link invalido.")


_DESCRICAO = {
    "confirmar": "Confirmar sua presenca na consulta.",
    "cancelar": "Cancelar sua consulta.",
}


@router.get("/{token}", summary="Ver o que o link faria (nao executa nada)")
async def ver_acao(token: str, db: AsyncSession = Depends(get_db)) -> dict:
    """Pre-visualizacao: previews de link (WhatsApp, e-mail) fazem GET e nunca podem alterar a consulta."""
    dados = _decodificar(token)
    if dados["acao"] not in _DESCRICAO:
        raise HTTPException(status_code=400, detail=f"Acao desconhecida: {dados['acao']}")
    consulta = await AgendaService(db).buscar_consulta_por_id(dados["consulta_id"])
    if not consulta:
        raise HTTPException(status_code=404, detail="Consulta nao encontrada")
    return {
        "acao": dados["acao"],
        "consulta_id": dados["consulta_id"],
        "mensagem": _DESCRICAO[dados["acao"]],
        "requer_confirmacao": True,
    }


@router.post("/{token}", summary="Executar acao via link tokenizado")
async def executar_acao(token: str, db: AsyncSession = Depends(get_db)) -> dict:
    """Confirma ou cancela a consulta do token (JWT)."""
    dados = _decodificar(token)
    consulta_id = dados["consulta_id"]
    acao = dados["acao"]
    agenda = AgendaService(db)

    if acao == "confirmar":
        consulta = await agenda.buscar_consulta_por_id(consulta_id)
        if not consulta:
            raise HTTPException(status_code=404, detail="Consulta nao encontrada")
        if consulta.status == AtendimentoStatus.AGENDADA:
            consulta.status = AtendimentoStatus.CONFIRMADA
            await db.flush()
            log.info("consulta_confirmada_por_link", atendimento_id=consulta_id)
        elif consulta.status != AtendimentoStatus.CONFIRMADA:
            raise HTTPException(status_code=409, detail="Esta consulta nao pode mais ser confirmada.")
        return {"acao": "confirmada", "consulta_id": consulta_id, "mensagem": "Presenca confirmada com sucesso!"}

    if acao == "cancelar":
        try:
            cancelado = await agenda.cancelar_consulta(consulta_id, motivo="Cancelado via link")
            cancelado.motivo_cancelamento = MotivoCancelamento.PACIENTE
        except ConsultaNaoEncontradaError:
            raise HTTPException(status_code=404, detail="Consulta nao encontrada")
        except (ConsultaJaCanceladaError, ConsultaJaRealizadaError) as e:
            raise HTTPException(status_code=409, detail=str(e))
        return {"acao": "cancelada", "consulta_id": consulta_id, "mensagem": "Consulta cancelada com sucesso."}

    raise HTTPException(status_code=400, detail=f"Acao desconhecida: {acao}")
