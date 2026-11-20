import asyncio
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import exists, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.models.atendimento import Atendimento, AtendimentoStatus
from app.models.slot import Slot, SlotStatus
from app.workers.celery_app import celery_app

log = structlog.get_logger(__name__)

# A fila de espera guarda o horário por 30 minutos (PRAZO_RESPOSTA_MIN) e ela mesma o devolve ao vencer.
# Esta rotina é a rede de segurança para reservas órfãs, por isso só age bem depois desse prazo.
RESERVA_MAXIMA_MINUTOS = 35


async def _limpar_slots_reservados(
    db: AsyncSession | None = None,
    agora: datetime | None = None,
    estabelecimento_id: int | None = None,
) -> int:
    """Devolve à agenda (DISPONIVEL) os slots RESERVADO cuja reserva passou do limite.

    Só mexe em RESERVADO vencido e sem atendimento ativo: um horário que já tem agendamento nunca é solto.
    Um único UPDATE condicional, seguro contra corrida com quem estiver aceitando a oferta.
    `db` e `estabelecimento_id` existem para teste; o job usa sessão própria e roda para todas as unidades.
    """
    limite = (agora or datetime.now(timezone.utc)) - timedelta(minutes=RESERVA_MAXIMA_MINUTOS)

    comando = (
        update(Slot)
        .where(
            Slot.status == SlotStatus.RESERVADO,
            Slot.reservado_em < limite,
            ~exists().where(
                Atendimento.slot_id == Slot.id,
                Atendimento.status != AtendimentoStatus.CANCELADA,
            ),
        )
        .values(status=SlotStatus.DISPONIVEL, reservado_em=None)
        .returning(Slot.id)
        .execution_options(synchronize_session=False)
    )
    if estabelecimento_id is not None:
        comando = comando.where(Slot.estabelecimento_id == estabelecimento_id)

    if db is not None:
        liberados = len((await db.execute(comando)).all())
    else:
        async with AsyncSessionLocal() as session:
            liberados = len((await session.execute(comando)).all())
            await session.commit()

    if liberados > 0:
        log.info("slots_reservados_liberados", quantidade=liberados)
    return liberados


@celery_app.task(name="app.workers.slot_cleanup.limpar_slots_reservados")
def limpar_slots_reservados() -> int:
    """Task Celery que libera slots RESERVADO expirados."""
    return asyncio.run(_limpar_slots_reservados())
