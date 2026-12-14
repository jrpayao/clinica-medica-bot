"""T176 — escalas validadas: respostas do paciente e leitura pela equipe."""

import pytest
from sqlalchemy import select

from app.models.caso import Caso, ModalidadeCaso, StatusCaso
from app.models.escala import EscalaResposta
from app.services import caso_service
from app.services.ia.triagem import orientacao_da_categoria
from tests.fabrica import cabecalho, criar_cliente, criar_estabelecimento

NOTA = "Instrumento de apoio; não constitui diagnóstico."


async def _cenario(db, status=StatusCaso.TRIAGEM):
    est = await criar_estabelecimento(db)
    cliente = await criar_cliente(db, est)
    await caso_service.salvar_config(db, est.id, ModalidadeCaso.ASSINCRONA, True, 9990, 24, "1")
    caso = await caso_service.criar_caso(db, cliente, ModalidadeCaso.ASSINCRONA)
    if status != StatusCaso.TRIAGEM:
        caso.status = status
        await db.flush()
    return est, cliente, caso, cabecalho(est, "PACIENTE_EXTERNO", cliente_id=cliente.id)


async def test_lista_definicoes(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.get("/v1/paciente/escalas", headers=h)
    assert r.status_code == 200
    corpo = r.json()
    assert [e["codigo"] for e in corpo] == ["PHQ9", "GAD7", "ASRS6"]
    assert len(corpo[0]["itens"]) == 9 and corpo[0]["opcoes"][0]["valor"] == 0


async def test_responder_pontua_e_persiste(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/GAD7", json={"respostas": [1] * 7}, headers=h)
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["pontuacao"] == 7 and corpo["faixa"] == "leve" and corpo["risco"] is False
    assert corpo["nota"] == NOTA and corpo["orientacao"] is None
    linhas = (await db_session.execute(select(EscalaResposta).where(EscalaResposta.caso_id == caso.id))).scalars().all()
    assert len(linhas) == 1 and linhas[0].estabelecimento_id == est.id and linhas[0].respostas == [1] * 7


async def test_codigo_em_minusculas_e_aceito(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/gad7", json={"respostas": [0] * 7}, headers=h)
    assert r.status_code == 200


async def test_escala_desconhecida_404(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/ISI", json={"respostas": [0] * 7}, headers=h)
    assert r.status_code == 404


@pytest.mark.parametrize("respostas", [[0] * 6, [0] * 6 + [4], [0] * 6 + [-1], [0] * 6 + ["a"], "x"])
async def test_respostas_invalidas_422(async_client, db_session, respostas):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/GAD7", json={"respostas": respostas}, headers=h)
    assert r.status_code == 422


async def test_caso_de_outro_paciente_404(async_client, db_session):
    est, cliente, caso, _ = await _cenario(db_session)
    outro = await criar_cliente(db_session, est, nome="Outro")
    h = cabecalho(est, "PACIENTE_EXTERNO", cliente_id=outro.id)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/GAD7", json={"respostas": [0] * 7}, headers=h)
    assert r.status_code == 404


@pytest.mark.parametrize(
    "status_caso",
    [StatusCaso.TRIAGEM, StatusCaso.AGUARDANDO_PAGAMENTO, StatusCaso.NA_FILA, StatusCaso.AGUARDANDO_PACIENTE],
)
async def test_reenvio_substitui_nos_status_permitidos(async_client, db_session, status_caso):
    est, cliente, caso, h = await _cenario(db_session, status_caso)
    url = f"/v1/paciente/casos/{caso.id}/escalas/GAD7"
    assert (await async_client.post(url, json={"respostas": [0] * 7}, headers=h)).status_code == 200
    r = await async_client.post(url, json={"respostas": [3] * 7}, headers=h)
    assert r.status_code == 200 and r.json()["pontuacao"] == 21
    linhas = (await db_session.execute(select(EscalaResposta).where(EscalaResposta.caso_id == caso.id))).scalars().all()
    assert len(linhas) == 1 and linhas[0].pontuacao == 21


@pytest.mark.parametrize("status_caso", [StatusCaso.EM_AVALIACAO, StatusCaso.CONCLUIDO, StatusCaso.CANCELADO])
async def test_envio_fora_dos_status_permitidos_409(async_client, db_session, status_caso):
    est, cliente, caso, h = await _cenario(db_session, status_caso)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/GAD7", json={"respostas": [0] * 7}, headers=h)
    assert r.status_code == 409


async def test_phq9_risco_marca_alerta_sem_mudar_status(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session, StatusCaso.NA_FILA)
    r = await async_client.post(
        f"/v1/paciente/casos/{caso.id}/escalas/PHQ9", json={"respostas": [0] * 8 + [1]}, headers=h
    )
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["risco"] is True and corpo["orientacao"] == orientacao_da_categoria("SAUDE_MENTAL")
    assert "188" in corpo["orientacao"]
    await db_session.refresh(caso)
    assert caso.alerta_risco is True and caso.risco_categoria == "SAUDE_MENTAL" and caso.status == StatusCaso.NA_FILA


async def test_phq9_risco_nao_sobrescreve_categoria_existente(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    caso.risco_categoria = "PSICOSE"
    await db_session.flush()
    await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/PHQ9", json={"respostas": [0] * 8 + [2]}, headers=h)
    await db_session.refresh(caso)
    assert caso.risco_categoria == "PSICOSE" and caso.alerta_risco is True


async def test_phq9_sem_risco_nao_marca_alerta(async_client, db_session):
    est, cliente, caso, h = await _cenario(db_session)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/PHQ9", json={"respostas": [3] * 8 + [0]}, headers=h)
    assert r.json()["risco"] is False and r.json()["orientacao"] is None
    await db_session.refresh(caso)
    assert caso.alerta_risco is False and caso.risco_categoria is None


async def test_respostas_nao_vao_para_o_log(async_client, db_session, caplog):
    import logging

    caplog.set_level(logging.DEBUG)
    est, cliente, caso, h = await _cenario(db_session)
    await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/PHQ9", json={"respostas": [0] * 8 + [3]}, headers=h)
    assert "[0, 0, 0, 0, 0, 0, 0, 0, 3]" not in caplog.text


async def test_equipe_le_resultados(async_client, db_session):
    est, cliente, caso, hp = await _cenario(db_session)
    await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/GAD7", json={"respostas": [2] * 7}, headers=hp)
    await async_client.post(f"/v1/paciente/casos/{caso.id}/escalas/PHQ9", json={"respostas": [0] * 8 + [1]}, headers=hp)
    for role in ("MEDICO", "ADMIN_ESTABELECIMENTO"):
        r = await async_client.get(f"/v1/casos/{caso.id}/escalas", headers=cabecalho(est, role))
        assert r.status_code == 200
        corpo = {e["escala"]: e for e in r.json()}
        assert set(corpo) == {"PHQ9", "GAD7"}
        assert corpo["GAD7"]["pontuacao"] == 14 and corpo["GAD7"]["faixa"] == "moderada" and corpo["GAD7"]["nota"] == NOTA
        assert corpo["PHQ9"]["risco"] is True


async def test_equipe_de_outra_unidade_404(async_client, db_session):
    est, cliente, caso, hp = await _cenario(db_session)
    outra = await criar_estabelecimento(db_session)
    r = await async_client.get(f"/v1/casos/{caso.id}/escalas", headers=cabecalho(outra, "MEDICO"))
    assert r.status_code == 404


async def test_paciente_nao_le_pela_rota_da_equipe(async_client, db_session):
    est, cliente, caso, hp = await _cenario(db_session)
    r = await async_client.get(f"/v1/casos/{caso.id}/escalas", headers=hp)
    assert r.status_code == 403
