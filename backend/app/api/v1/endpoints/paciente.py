"""Área própria do paciente (token PACIENTE_EXTERNO): só enxerga e altera o que é dele.

O cliente vem sempre do token (get_cliente_atual); nenhum id de cliente é aceito na URL.
Atendimento de outro paciente se comporta como inexistente (404).
"""

from datetime import datetime

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.dependencies import get_cliente_atual
from app.core.database import get_db
from app.core.redis import get_redis_client
from app.core.tempo import agora_local, fuso_do_estabelecimento
from app.models.atendimento import Atendimento, AtendimentoStatus, MotivoCancelamento
from app.models.cliente import Cliente
from app.models.especialidade import Especialidade
from app.models.profissional import Profissional
from app.models.slot import Slot
from app.schemas.paciente import AtendimentoPacienteOut, CancelamentoPacienteIn
from app.services.agenda_service import ConsultaJaCanceladaError, ConsultaJaRealizadaError, ConsultaNaoEncontradaError
from app.services.reagendamento_service import cancelar_com_motivo

log = structlog.get_logger(__name__)

router = APIRouter(prefix="/paciente", tags=["Paciente"])

# Depois do check-in a consulta é da recepção: o paciente não cancela mais sozinho.
STATUS_CANCELAVEIS = (AtendimentoStatus.AGENDADA, AtendimentoStatus.CONFIRMADA)


def _consulta_do_paciente(
    atendimento: Atendimento, slot: Slot, profissional: str, especialidade: str, agora: datetime
) -> AtendimentoPacienteOut:
    """`agora` é o relógio da unidade: slots guardam data e hora locais, e o servidor roda em UTC."""
    futura = datetime.combine(slot.data, slot.hora_inicio) > agora
    return AtendimentoPacienteOut(
        id=atendimento.id,
        data=slot.data,
        hora_inicio=slot.hora_inicio,
        hora_fim=slot.hora_fim,
        profissional_nome=profissional,
        especialidade_nome=especialidade,
        modalidade=atendimento.modalidade,
        status=atendimento.status,
        pode_cancelar=futura and atendimento.status in STATUS_CANCELAVEIS,
    )


async def _consultas_do_paciente(
    db: AsyncSession, cliente: Cliente, atendimento_id: int | None = None
) -> list[AtendimentoPacienteOut]:
    consulta = (
        select(Atendimento, Slot, Profissional.nome, Especialidade.nome)
        .join(Slot, Slot.id == Atendimento.slot_id)
        .join(Profissional, Profissional.id == Atendimento.profissional_id)
        .join(Especialidade, Especialidade.id == Atendimento.especialidade_id)
        .where(
            Atendimento.cliente_id == cliente.id,
            Atendimento.estabelecimento_id == cliente.estabelecimento_id,
        )
    )
    if atendimento_id is not None:
        consulta = consulta.where(Atendimento.id == atendimento_id)
    linhas = (await db.execute(consulta)).all()
    agora = agora_local(await fuso_do_estabelecimento(db, cliente.estabelecimento_id))
    consultas = [_consulta_do_paciente(a, s, prof, esp, agora) for a, s, prof, esp in linhas]
    inicio = {c.id: datetime.combine(c.data, c.hora_inicio) for c in consultas}
    proximas = sorted((c for c in consultas if inicio[c.id] >= agora), key=lambda c: inicio[c.id])
    passadas = sorted((c for c in consultas if inicio[c.id] < agora), key=lambda c: inicio[c.id], reverse=True)
    return proximas + passadas


@router.get(
    "/atendimentos",
    response_model=list[AtendimentoPacienteOut],
    summary="Minhas consultas (próximas primeiro)",
)
async def listar_meus_atendimentos(
    cliente: Cliente = Depends(get_cliente_atual),
    db: AsyncSession = Depends(get_db),
) -> list[AtendimentoPacienteOut]:
    return await _consultas_do_paciente(db, cliente)


@router.post(
    "/atendimentos/{atendimento_id}/cancelar",
    response_model=AtendimentoPacienteOut,
    summary="Cancelar uma consulta minha",
)
async def cancelar_meu_atendimento(
    atendimento_id: int,
    dados: CancelamentoPacienteIn,
    cliente: Cliente = Depends(get_cliente_atual),
    db: AsyncSession = Depends(get_db),
) -> AtendimentoPacienteOut:
    propria = await _consultas_do_paciente(db, cliente, atendimento_id)
    if not propria:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Atendimento nao encontrado")
    if not propria[0].pode_cancelar:
        # Já cancelada, em atendimento, realizada, ou com horário de início passado
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Esta consulta não pode mais ser cancelada pelo portal. Fale com a recepção.",
        )
    try:
        await cancelar_com_motivo(
            db,
            get_redis_client(),
            atendimento_id=atendimento_id,
            texto_motivo=dados.motivo,
            origem=MotivoCancelamento.PACIENTE,
            estabelecimento_id=cliente.estabelecimento_id,
        )
    except ConsultaNaoEncontradaError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except (ConsultaJaCanceladaError, ConsultaJaRealizadaError) as e:
        raise HTTPException(status_code=409, detail=str(e))
    log.info("paciente_cancelou_atendimento", atendimento_id=atendimento_id, cliente_id=cliente.id)
    return (await _consultas_do_paciente(db, cliente, atendimento_id))[0]
