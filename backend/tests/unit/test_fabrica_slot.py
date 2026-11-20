"""A fabrica de slots nao pode quebrar em horarios perto da meia-noite (flake das 23h)."""

from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.slot import Slot
from tests.fabrica import criar_slot


def _db():
    db = MagicMock()
    db.flush = AsyncMock()
    return db


@pytest.mark.parametrize(
    ("hora", "fim"),
    [(time(23, 30), time(23, 59)), (time(23, 45), time(23, 59)), (time(9, 45), time(10, 15)), (time(8, 0), time(8, 30))],
)
async def test_criar_slot_calcula_o_fim_em_qualquer_hora(hora, fim):
    slot = await criar_slot(_db(), MagicMock(id=1), MagicMock(id=1), hora=hora)
    assert isinstance(slot, Slot)
    assert (slot.hora_inicio, slot.hora_fim) == (hora, fim)


async def test_criar_slot_as_23h30_locais_usa_o_dia_do_teste():
    """Com o relogio local em 23:30, 'agora + 10 min' vira 23:40 do mesmo dia: o slot nasce sem erro."""
    agora = datetime(2026, 11, 19, 23, 30)
    inicio = agora + timedelta(minutes=10)
    slot = await criar_slot(_db(), MagicMock(id=1), MagicMock(id=1), data=inicio.date(), hora=inicio.time())
    assert slot.data == date(2026, 11, 19)
    assert slot.hora_inicio == time(23, 40)
    assert slot.hora_fim == time(23, 59)
