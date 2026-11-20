"""Jobs Celery para envio de lembretes de consulta.

D-1: Lembrete 24 horas antes da consulta.
H-2: Lembrete 2 horas antes da consulta.
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import settings
from app.core.tempo import fuso_valido
from app.models.atendimento import Atendimento, AtendimentoStatus
from app.models.estabelecimento import EstabelecimentoSaude
from app.models.slot import Slot
from app.services.mensageria import instancia_da_unidade
from app.services.notificacao_service import enviar_email, template_email_lembrete
from app.services.whatsapp_service import (
    enviar_mensagem_whatsapp,
    template_lembrete_consulta,
)
from app.workers.base import executar
from app.workers.celery_app import celery_app

log = structlog.get_logger(__name__)

# Cancelada, realizada, falta etc. não recebem lembrete; agendada e confirmada, sim
STATUS_COM_LEMBRETE = (AtendimentoStatus.AGENDADA, AtendimentoStatus.CONFIRMADA)
JANELA_H2 = timedelta(hours=2)
H2_HORA_INICIO, H2_HORA_FIM = 7, 22  # o H-2 não sai de madrugada (o D-1 já avisou)
_MARCADOR = {"D-1": "lembrete_d1_enviado_em", "H-2": "lembrete_h2_enviado_em"}


async def _candidatos(
    db: AsyncSession, tipo: str, agora_utc: datetime, estabelecimento_id: int | None
) -> list[Atendimento]:
    """Atendimentos ainda sem o lembrete `tipo` cujo horário, no fuso da própria unidade, cai na janela.

    O slot guarda data/hora locais; a busca em SQL é folgada (dia UTC -1 a +2) e o corte exato é
    feito aqui com o relógio de cada unidade.
    """
    marcador = getattr(Atendimento, _MARCADOR[tipo])
    dia_utc = agora_utc.date()
    consulta = (
        select(Atendimento, EstabelecimentoSaude.timezone)
        .join(Slot, Atendimento.slot_id == Slot.id)
        .join(EstabelecimentoSaude, Atendimento.estabelecimento_id == EstabelecimentoSaude.id)
        .where(
            Atendimento.status.in_(STATUS_COM_LEMBRETE),
            marcador.is_(None),
            Slot.data >= dia_utc - timedelta(days=1),
            Slot.data <= dia_utc + timedelta(days=2),
        )
        .options(
            joinedload(Atendimento.cliente),
            joinedload(Atendimento.profissional),
            joinedload(Atendimento.especialidade),
            joinedload(Atendimento.slot),
        )
        .order_by(Atendimento.id)
    )
    if estabelecimento_id is not None:
        consulta = consulta.where(Atendimento.estabelecimento_id == estabelecimento_id)

    escolhidos = []
    for atendimento, fuso in (await db.execute(consulta)).unique().all():
        agora = agora_utc.astimezone(ZoneInfo(fuso_valido(fuso))).replace(tzinfo=None)
        slot = atendimento.slot
        if tipo == "D-1":
            # Só na faixa diurna da unidade; a primeira rodada dentro dela envia o que ficou pendente
            na_faixa = settings.lembrete_d1_hora_inicio <= agora.hour < settings.lembrete_d1_hora_fim
            na_janela = na_faixa and slot.data == agora.date() + timedelta(days=1)
        else:
            inicio = datetime.combine(slot.data, slot.hora_inicio)
            na_janela = H2_HORA_INICIO <= agora.hour < H2_HORA_FIM and agora < inicio <= agora + JANELA_H2
        if na_janela:
            escolhidos.append(atendimento)
    return escolhidos


async def buscar_consultas_para_lembrete_d1(
    db: AsyncSession, agora_utc: datetime | None = None, estabelecimento_id: int | None = None
) -> list[Atendimento]:
    """Atendimentos de amanhã (no fuso da unidade) que ainda não receberam o D-1."""
    return await _candidatos(db, "D-1", agora_utc or datetime.now(UTC), estabelecimento_id)


async def buscar_consultas_para_lembrete_h2(
    db: AsyncSession, agora_utc: datetime | None = None, estabelecimento_id: int | None = None
) -> list[Atendimento]:
    """Atendimentos que começam nas próximas 2 horas (relógio da unidade) e ainda sem o H-2."""
    return await _candidatos(db, "H-2", agora_utc or datetime.now(UTC), estabelecimento_id)


async def _definir_marcador(db: AsyncSession, atendimento: Atendimento, tipo: str, valor: datetime | None) -> bool:
    """Grava o marcador de envio; ao marcar (valor não nulo) só vale se ainda estava vazio."""
    coluna = getattr(Atendimento, _MARCADOR[tipo])
    comando = update(Atendimento).where(Atendimento.id == atendimento.id)
    if valor is not None:
        comando = comando.where(coluna.is_(None))
    resultado = await db.execute(
        comando.values({_MARCADOR[tipo]: valor}).execution_options(synchronize_session=False)
    )
    if resultado.rowcount != 1:
        return False
    setattr(atendimento, _MARCADOR[tipo], valor)
    return True


async def processar_lembretes(
    db: AsyncSession,
    tipo: str,
    agora_utc: datetime | None = None,
    estabelecimento_id: int | None = None,
    enviar: Callable[..., Awaitable[bool]] | None = None,
) -> dict:
    """Envia os lembretes `tipo` ("D-1" ou "H-2") pendentes, no máximo uma vez por atendimento.

    O marcador é gravado e confirmado antes do envio (uma execução concorrente não repete); se
    nenhum canal entregar, é desfeito para a próxima rodada tentar de novo.
    """
    agora_utc = agora_utc or datetime.now(UTC)
    enviar = enviar or enviar_lembrete
    enviados = 0
    for atendimento in await _candidatos(db, tipo, agora_utc, estabelecimento_id):
        if not await _definir_marcador(db, atendimento, tipo, agora_utc):
            continue
        await db.commit()
        try:
            instancia = await instancia_da_unidade(db, atendimento.estabelecimento_id)
            if await enviar(atendimento, tipo=tipo, instancia=instancia):
                enviados += 1
                continue
        except Exception as erro:  # um envio com defeito não derruba o lote
            log.error("lembrete_falhou", atendimento_id=atendimento.id, tipo=tipo, erro=type(erro).__name__)
        await _definir_marcador(db, atendimento, tipo, None)
        await db.commit()
    return {"enviados": enviados}


async def enviar_lembrete(atendimento, tipo: str = "D-1", instancia: str | None = None) -> bool:
    """Envia lembrete via WhatsApp e email para um atendimento.

    Falha em um canal nao impede envio no outro. Devolve True se ao menos um canal entregou.
    """
    paciente = atendimento.cliente
    medico = atendimento.profissional
    especialidade = atendimento.especialidade
    slot = atendimento.slot

    # WhatsApp
    msg_wa = template_lembrete_consulta(
        paciente_nome=paciente.nome,
        medico_nome=medico.nome,
        especialidade=especialidade.nome,
        data=slot.data,
        hora=slot.hora_inicio,
    )
    wa_ok = await enviar_mensagem_whatsapp(
        telefone=paciente.telefone,
        mensagem=msg_wa,
        instancia=instancia,
    )

    # Email
    assunto, corpo = template_email_lembrete(
        paciente_nome=paciente.nome,
        medico_nome=medico.nome,
        especialidade=especialidade.nome,
        data=slot.data,
        hora=slot.hora_inicio,
    )
    email_ok = await enviar_email(
        destinatario=paciente.email,
        assunto=assunto,
        corpo_html=corpo,
    )

    log.info(
        "lembrete_enviado",
        atendimento_id=atendimento.id,
        tipo=tipo,
        whatsapp=wa_ok,
        email=email_ok,
    )
    return bool(wa_ok or email_ok)


@celery_app.task(name="enviar_lembretes_d1")
def enviar_lembretes_d1() -> dict:
    """Task Celery: envia lembretes D-1 (24h antes)."""
    return executar(lambda db, _redis: processar_lembretes(db, "D-1"))


@celery_app.task(name="enviar_lembretes_h2")
def enviar_lembretes_h2() -> dict:
    """Task Celery: envia lembretes H-2 (2h antes)."""
    return executar(lambda db, _redis: processar_lembretes(db, "H-2"))
