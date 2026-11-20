"""Testes unitários — Estado RESERVADO no slot (T84).

Cobre:
- SlotStatus tem valor RESERVADO
- Slot tem campo reservado_em (datetime nullable)
- limpar_slots_reservados_expirados libera slots RESERVADO com mais de 10 min
- Slots RESERVADO dentro do prazo não são liberados
- Função retorna a contagem de slots liberados
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.slot import Slot, SlotStatus


# ============================================================
# SlotStatus
# ============================================================

def test_slot_status_tem_reservado():
    """RF: SlotStatus deve ter valor RESERVADO."""
    assert hasattr(SlotStatus, "RESERVADO")
    assert SlotStatus.RESERVADO == "RESERVADO"


def test_slot_status_tem_todos_os_valores():
    """Não regredir os valores existentes."""
    valores = {s.value for s in SlotStatus}
    assert "DISPONIVEL" in valores
    assert "AGENDADO" in valores
    assert "BLOQUEADO" in valores
    assert "RESERVADO" in valores


# ============================================================
# Slot.reservado_em
# ============================================================

def test_slot_tem_campo_reservado_em():
    """RF: Slot deve ter campo reservado_em (nullable datetime)."""
    assert hasattr(Slot, "reservado_em")


def test_slot_reservado_em_e_nullable():
    """reservado_em deve aceitar None."""
    col = Slot.__table__.columns["reservado_em"]
    assert col.nullable is True


# ============================================================
# Worker de limpeza (T166: UPDATE condicional; cenarios com banco em tests/integration/test_reserva_atomica.py)
# ============================================================

async def test_limpar_slots_reservados_usa_um_update_condicional_e_comita():
    """Um unico UPDATE ... RETURNING solta so RESERVADO vencido e sem atendimento ativo."""
    from app.workers.slot_cleanup import _limpar_slots_reservados

    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.all.return_value = [(1,), (2,)]
    mock_session.execute.return_value = mock_result
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)

    with patch("app.workers.slot_cleanup.AsyncSessionLocal", return_value=mock_session):
        count = await _limpar_slots_reservados()

    assert count == 2
    mock_session.execute.assert_awaited_once()
    assert str(mock_session.execute.call_args.args[0]).lower().startswith("update slots")
    mock_session.commit.assert_awaited_once()


async def test_limpar_slots_reservados_retorna_zero_quando_nenhum():
    """Sem slots vencidos, devolve 0."""
    from app.workers.slot_cleanup import _limpar_slots_reservados

    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.all.return_value = []
    mock_session.execute.return_value = mock_result
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)

    with patch("app.workers.slot_cleanup.AsyncSessionLocal", return_value=mock_session):
        count = await _limpar_slots_reservados()

    assert count == 0
