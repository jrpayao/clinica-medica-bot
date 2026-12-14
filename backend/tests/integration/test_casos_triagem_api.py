"""T175 — triagem de risco antes do pagamento (POST /v1/paciente/casos/{id}/triagem)."""

import logging

import pytest
from sqlalchemy import select

from app.models.caso import Caso, CasoStatusHistorico, ModalidadeCaso, StatusCaso
from app.services import caso_service
from app.services.ia.triagem import orientacao_da_categoria
from tests.fabrica import cabecalho, criar_cliente, criar_estabelecimento

SINAIS_LIMPOS = {
    "ideacao_suicida": False,
    "alucinacoes": False,
    "agitacao_sem_dormir": False,
    "intoxicacao": False,
    "emergencia_fisica": False,
}


async def _cenario(db, **sinais):
    est = await criar_estabelecimento(db)
    cliente = await criar_cliente(db, est)
    await caso_service.salvar_config(db, est.id, ModalidadeCaso.ASSINCRONA, True, 9990, 24, "1")
    caso = await caso_service.criar_caso(db, cliente, ModalidadeCaso.ASSINCRONA)
    return est, cliente, caso, cabecalho(est, "PACIENTE_EXTERNO", cliente_id=cliente.id)


def _corpo(queixa="Dor de cabeça há três dias, piora com a luz", **sinais):
    return {"queixa": queixa, "sinais": {**SINAIS_LIMPOS, **sinais}}


@pytest.mark.parametrize(
    ("sinal", "categoria"),
    [
        ("ideacao_suicida", "SAUDE_MENTAL"),
        ("alucinacoes", "PSICOSE"),
        ("agitacao_sem_dormir", "MANIA"),
        ("intoxicacao", "CLINICA"),
        ("emergencia_fisica", "CLINICA"),
    ],
)
async def test_cada_sinal_bloqueia_com_a_categoria_certa(async_client, db_session, sinal, categoria):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(**{sinal: True}), headers=h)
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["bloqueado"] is True
    assert corpo["categoria"] == categoria
    assert corpo["orientacao"] == orientacao_da_categoria(categoria)
    assert corpo["caso"]["status"] == "BLOQUEADO_RISCO"
    await db_session.refresh(caso)
    assert caso.status == StatusCaso.BLOQUEADO_RISCO
    assert caso.risco_categoria == categoria and caso.alerta_risco is True
    assert caso.triagem_aprovada_em is None and caso.queixa is None


async def test_queixa_com_risco_bloqueia(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(
        f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo("estou ouvindo vozes que mandam em mim"), headers=h
    )
    assert r.json()["bloqueado"] is True and r.json()["categoria"] == "PSICOSE"
    assert "CAPS" in r.json()["orientacao"]


async def test_triagem_limpa_aprova_e_guarda_queixa(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(), headers=h)
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["bloqueado"] is False and corpo["categoria"] is None and corpo["orientacao"] is None
    assert corpo["caso"]["status"] == "TRIAGEM" and corpo["caso"]["triagem_aprovada_em"]
    await db_session.refresh(caso)
    assert caso.queixa == "Dor de cabeça há três dias, piora com a luz"
    assert caso.alerta_risco is False


async def test_triagem_so_uma_vez(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    url = f"/v1/paciente/casos/{caso.id}/triagem"
    assert (await async_client.post(url, json=_corpo(), headers=h)).status_code == 200
    assert (await async_client.post(url, json=_corpo("outra queixa"), headers=h)).status_code == 409
    await db_session.refresh(caso)
    assert caso.queixa.startswith("Dor de cabeça")


async def test_caso_bloqueado_nao_recebe_nova_triagem(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    url = f"/v1/paciente/casos/{caso.id}/triagem"
    assert (await async_client.post(url, json=_corpo(alucinacoes=True), headers=h)).status_code == 200
    r = await async_client.post(url, json=_corpo(), headers=h)
    assert r.status_code == 409


async def test_triagem_de_caso_de_outro_paciente_e_404(async_client, db_session):
    est, cliente, caso, _ = await _cenario(db_session)
    outro = await criar_cliente(db_session, est, nome="Outro")
    h = cabecalho(est, "PACIENTE_EXTERNO", cliente_id=outro.id)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(), headers=h)
    assert r.status_code == 404
    await db_session.refresh(caso)
    assert caso.triagem_aprovada_em is None


async def test_triagem_de_caso_de_outra_unidade_e_404(async_client, db_session):
    est, cliente, caso, _ = await _cenario(db_session)
    outra = await criar_estabelecimento(db_session)
    h = cabecalho(outra, "PACIENTE_EXTERNO", cliente_id=cliente.id)  # identidade da unidade A com token da B
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(), headers=h)
    assert r.status_code in (401, 404)
    do_outro = await criar_cliente(db_session, outra)
    h = cabecalho(outra, "PACIENTE_EXTERNO", cliente_id=do_outro.id)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(), headers=h)
    assert r.status_code == 404


async def test_triagem_fora_do_status_triagem_e_409(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    await caso_service.transicionar(db_session, caso, StatusCaso.CANCELADO)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(), headers=h)
    assert r.status_code == 409


async def test_staff_nao_usa_a_triagem_do_paciente(async_client, db_session):
    est, cliente, caso, _ = await _cenario(db_session)
    r = await async_client.post(
        f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(), headers=cabecalho(est, "RECEPCIONISTA")
    )
    assert r.status_code in (401, 403)


@pytest.mark.parametrize(
    "corpo",
    [
        {"queixa": "ab", "sinais": SINAIS_LIMPOS},
        {"queixa": "x" * 2001, "sinais": SINAIS_LIMPOS},
        {"queixa": "dor de cabeça forte"},
        {"queixa": "dor de cabeça forte", "sinais": {"ideacao_suicida": False}},
    ],
)
async def test_corpo_invalido_422(async_client, db_session, corpo):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=corpo, headers=h)
    assert r.status_code == 422


async def test_bloqueado_nao_consente_nem_vai_ao_pagamento(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(emergencia_fisica=True), headers=h)
    assert (await async_client.post(f"/v1/paciente/casos/{caso.id}/consentimento", headers=h)).status_code == 409
    await db_session.refresh(caso)
    with pytest.raises(caso_service.CasoErro):
        await caso_service.transicionar(db_session, caso, StatusCaso.AGUARDANDO_PAGAMENTO)
    assert caso.status == StatusCaso.BLOQUEADO_RISCO


async def test_fluxo_completo_triagem_consentimento_pagamento(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    assert (await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(), headers=h)).status_code == 200
    assert (await async_client.post(f"/v1/paciente/casos/{caso.id}/consentimento", headers=h)).status_code == 200
    await db_session.refresh(caso)
    await caso_service.transicionar(db_session, caso, StatusCaso.AGUARDANDO_PAGAMENTO)
    assert caso.status == StatusCaso.AGUARDANDO_PAGAMENTO


async def test_bloqueio_grava_historico(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(ideacao_suicida=True), headers=h)
    historico = (
        await db_session.execute(select(CasoStatusHistorico).where(CasoStatusHistorico.caso_id == caso.id))
    ).scalars().all()
    assert [(x.status_anterior, x.status_novo) for x in historico] == [(StatusCaso.TRIAGEM, StatusCaso.BLOQUEADO_RISCO)]


async def test_log_nao_traz_a_queixa(async_client, db_session):
    from structlog.testing import capture_logs

    est, cliente, caso, h = await _cenario(db_session)
    queixa = "estou ouvindo vozes segredo-unico-123"
    with capture_logs() as logs:
        await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(queixa), headers=h)
    assert logs
    assert "segredo-unico-123" not in str(logs)
    assert any(x.get("caso_id") == caso.id and x.get("categoria") == "PSICOSE" for x in logs)


async def test_novo_caso_logo_apos_bloqueio_e_409_com_a_orientacao(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    await async_client.post(f"/v1/paciente/casos/{caso.id}/triagem", json=_corpo(alucinacoes=True), headers=h)
    r = await async_client.post("/v1/paciente/casos", json={"modalidade": "ASSINCRONA"}, headers=h)
    assert r.status_code == 409
    assert r.json()["detail"] == orientacao_da_categoria("PSICOSE")
