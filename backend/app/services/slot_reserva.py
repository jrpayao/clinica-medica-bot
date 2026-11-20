"""Tomada atômica de horários (slots).

Duas pessoas podem tentar o mesmo horário no mesmo instante (portal, WhatsApp, recepção, fila de espera).
Ler o status e depois gravar deixa uma janela em que as duas passam. Aqui a checagem e a troca de status
acontecem num único UPDATE condicional: o banco serializa e só um dos pedidos recebe a linha de volta.
"""

from datetime import datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.slot import Slot, SlotStatus


async def tomar_slot(
    db: AsyncSession,
    slot_id: int,
    *,
    de: SlotStatus = SlotStatus.DISPONIVEL,
    para: SlotStatus = SlotStatus.AGENDADO,
    estabelecimento_id: int | None = None,
    reservado_em: datetime | None = None,
) -> bool:
    """Troca o status do slot de `de` para `para` só se ele ainda estiver em `de`.

    Devolve True se este chamador ficou com o horário; False se outro chegou antes (ou ele não existe
    na unidade). `reservado_em` é gravado junto (None limpa o campo).
    """
    comando = (
        update(Slot)
        .where(Slot.id == slot_id, Slot.status == de)
        .values(status=para, reservado_em=reservado_em)
        .returning(Slot.id)
        .execution_options(synchronize_session="fetch")
    )
    if estabelecimento_id is not None:
        comando = comando.where(Slot.estabelecimento_id == estabelecimento_id)
    return (await db.execute(comando)).scalar_one_or_none() is not None
