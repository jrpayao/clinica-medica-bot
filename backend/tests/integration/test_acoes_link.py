"""Link tokenizado: GET so mostra o que a acao faria; POST executa (link preview nao pode cancelar)."""

from app.models.atendimento import AtendimentoStatus
from app.models.slot import SlotStatus
from app.services.link_tokenizado import criar_token_acao
from tests.fabrica import (
    criar_atendimento,
    criar_cliente,
    criar_especialidade,
    criar_estabelecimento,
    criar_profissional,
    criar_slot,
)


async def _cenario(db):
    est = await criar_estabelecimento(db)
    esp = await criar_especialidade(db, est)
    prof = await criar_profissional(db, est, esp)
    cli = await criar_cliente(db, est)
    slot = await criar_slot(db, est, prof)
    at = await criar_atendimento(db, slot, cli, prof)
    return at, slot


async def test_get_cancelar_nao_cancela(async_client, db_session):
    at, slot = await _cenario(db_session)
    token = criar_token_acao(at.id, "cancelar")

    r = await async_client.get(f"/v1/acoes/{token}")

    assert r.status_code == 200
    assert r.json()["acao"] == "cancelar"
    await db_session.refresh(at)
    assert at.status == AtendimentoStatus.AGENDADA


async def test_post_cancelar_cancela_e_libera_slot(async_client, db_session):
    at, slot = await _cenario(db_session)
    r = await async_client.post(f"/v1/acoes/{criar_token_acao(at.id, 'cancelar')}")

    assert r.status_code == 200
    await db_session.refresh(at)
    await db_session.refresh(slot)
    assert at.status == AtendimentoStatus.CANCELADA
    assert slot.status == SlotStatus.DISPONIVEL


async def test_post_confirmar_realmente_confirma(async_client, db_session):
    at, _ = await _cenario(db_session)
    r = await async_client.post(f"/v1/acoes/{criar_token_acao(at.id, 'confirmar')}")

    assert r.status_code == 200
    await db_session.refresh(at)
    assert at.status == AtendimentoStatus.CONFIRMADA


async def test_post_confirmar_em_consulta_cancelada_da_409(async_client, db_session):
    at, _ = await _cenario(db_session)
    at.status = AtendimentoStatus.CANCELADA
    await db_session.flush()
    r = await async_client.post(f"/v1/acoes/{criar_token_acao(at.id, 'confirmar')}")
    assert r.status_code == 409
