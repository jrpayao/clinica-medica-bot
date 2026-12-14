"""T174 — API de modalidades por unidade e de casos (paciente e equipe)."""

from app.services import caso_service
from app.models.caso import ModalidadeCaso
from tests.fabrica import cabecalho, criar_cliente, criar_estabelecimento


def _corpo(**extra):
    return {"ativa": True, "preco_centavos": 12000, "prazo_horas": 12, "termo_versao": "2", **extra}


def _paciente(est, cliente):
    return cabecalho(est, "PACIENTE_EXTERNO", cliente_id=cliente.id)


# ── Configuração (equipe) ────────────────────────────────────────────────────

async def test_get_modalidades_devolve_padroes(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    r = await async_client.get("/v1/modalidades", headers=cabecalho(est))
    assert r.status_code == 200
    por_nome = {m["modalidade"]: m for m in r.json()}
    assert por_nome["ASSINCRONA"] == {
        "modalidade": "ASSINCRONA", "ativa": False, "preco_centavos": 9990, "prazo_horas": 24, "termo_versao": "1",
    }
    assert por_nome["CHAT"]["preco_centavos"] == 14990 and por_nome["CHAT"]["prazo_horas"] == 1


async def test_put_modalidade_faz_upsert(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    r = await async_client.put("/v1/modalidades/CHAT", json=_corpo(), headers=cabecalho(est))
    assert r.status_code == 200
    assert r.json()["ativa"] is True and r.json()["preco_centavos"] == 12000
    r = await async_client.put("/v1/modalidades/CHAT", json=_corpo(ativa=False), headers=cabecalho(est))
    assert r.json()["ativa"] is False
    lista = (await async_client.get("/v1/modalidades", headers=cabecalho(est))).json()
    assert {m["modalidade"]: m["ativa"] for m in lista} == {"ASSINCRONA": False, "CHAT": False}


async def test_put_valida_preco_e_prazo(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    h = cabecalho(est)
    for corpo in (_corpo(preco_centavos=0), _corpo(prazo_horas=0), _corpo(prazo_horas=169)):
        r = await async_client.put("/v1/modalidades/ASSINCRONA", json=corpo, headers=h)
        assert r.status_code == 422
    r = await async_client.put("/v1/modalidades/ASSINCRONA", json=_corpo(prazo_horas=168), headers=h)
    assert r.status_code == 200
    assert (await async_client.put("/v1/modalidades/XPTO", json=_corpo(), headers=h)).status_code == 422


async def test_matriz_de_papeis_da_configuracao(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    for role in ("RECEPCIONISTA", "MEDICO"):
        h = cabecalho(est, role, profissional_id=1)
        assert (await async_client.get("/v1/modalidades", headers=h)).status_code == 200
        assert (await async_client.put("/v1/modalidades/CHAT", json=_corpo(), headers=h)).status_code == 403
    hp = _paciente(est, cliente)
    assert (await async_client.get("/v1/modalidades", headers=hp)).status_code == 403
    assert (await async_client.put("/v1/modalidades/CHAT", json=_corpo(), headers=hp)).status_code == 403
    # ADMIN_GLOBAL com token escopado na unidade
    hg = cabecalho(est, "ADMIN_GLOBAL")
    assert (await async_client.put("/v1/modalidades/CHAT", json=_corpo(), headers=hg)).status_code == 200
    assert (await async_client.get("/v1/modalidades", headers=hg)).status_code == 200


async def test_admin_da_unidade_a_nao_altera_unidade_b(async_client, db_session):
    a = await criar_estabelecimento(db_session)
    b = await criar_estabelecimento(db_session)
    await async_client.put("/v1/modalidades/CHAT", json=_corpo(), headers=cabecalho(a))
    lista_b = (await async_client.get("/v1/modalidades", headers=cabecalho(b))).json()
    assert all(m["ativa"] is False for m in lista_b)


# ── Paciente ─────────────────────────────────────────────────────────────────

async def test_paciente_ve_so_modalidades_ativas(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    h = _paciente(est, cliente)
    assert (await async_client.get("/v1/paciente/modalidades", headers=h)).json() == []
    await caso_service.salvar_config(db_session, est.id, ModalidadeCaso.CHAT, True, 14990, 1, "1")
    r = await async_client.get("/v1/paciente/modalidades", headers=h)
    assert r.json() == [{"modalidade": "CHAT", "preco_centavos": 14990, "prazo_horas": 1}]


async def test_criar_caso_modalidade_inativa_409(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    r = await async_client.post(
        "/v1/paciente/casos", json={"modalidade": "ASSINCRONA"}, headers=_paciente(est, cliente)
    )
    assert r.status_code == 409
    assert r.json()["detail"] == "Modalidade indisponível nesta unidade"


async def test_criar_caso_201_e_depois_200_com_o_mesmo(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    await caso_service.salvar_config(db_session, est.id, ModalidadeCaso.ASSINCRONA, True, 9990, 24, "1")
    h = _paciente(est, cliente)
    r1 = await async_client.post("/v1/paciente/casos", json={"modalidade": "ASSINCRONA"}, headers=h)
    assert r1.status_code == 201
    assert r1.json()["status"] == "TRIAGEM" and r1.json()["preco_centavos"] == 9990
    r2 = await async_client.post("/v1/paciente/casos", json={"modalidade": "ASSINCRONA"}, headers=h)
    assert r2.status_code == 200 and r2.json()["id"] == r1.json()["id"]
    assert "cpf" not in r1.json()


async def test_listagem_e_detalhe_so_dos_proprios_casos(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    ana = await criar_cliente(db_session, est, nome="Ana")
    bia = await criar_cliente(db_session, est, nome="Bia")
    await caso_service.salvar_config(db_session, est.id, ModalidadeCaso.ASSINCRONA, True, 9990, 24, "1")
    caso_ana = (
        await async_client.post("/v1/paciente/casos", json={"modalidade": "ASSINCRONA"}, headers=_paciente(est, ana))
    ).json()
    lista_bia = await async_client.get("/v1/paciente/casos", headers=_paciente(est, bia))
    assert lista_bia.json() == []
    lista_ana = await async_client.get("/v1/paciente/casos", headers=_paciente(est, ana))
    assert [c["id"] for c in lista_ana.json()] == [caso_ana["id"]]
    assert (await async_client.get(f"/v1/paciente/casos/{caso_ana['id']}", headers=_paciente(est, ana))).status_code == 200
    assert (await async_client.get(f"/v1/paciente/casos/{caso_ana['id']}", headers=_paciente(est, bia))).status_code == 404


async def test_cancelar_so_de_triagem_ou_aguardando_pagamento(async_client, db_session):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    await caso_service.salvar_config(db_session, est.id, ModalidadeCaso.ASSINCRONA, True, 9990, 24, "1")
    h = _paciente(est, cliente)
    caso = (await async_client.post("/v1/paciente/casos", json={"modalidade": "ASSINCRONA"}, headers=h)).json()
    r = await async_client.post(f"/v1/paciente/casos/{caso['id']}/cancelar", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "CANCELADO"
    assert (await async_client.post(f"/v1/paciente/casos/{caso['id']}/cancelar", headers=h)).status_code == 409


async def test_cancelar_caso_na_fila_e_409(async_client, db_session):
    from datetime import UTC, datetime

    from app.models.caso import StatusCaso

    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    await caso_service.salvar_config(db_session, est.id, ModalidadeCaso.ASSINCRONA, True, 9990, 24, "1")
    caso = await caso_service.criar_caso(db_session, cliente, ModalidadeCaso.ASSINCRONA)
    caso.triagem_aprovada_em = datetime.now(UTC)
    await caso_service.registrar_consentimento(db_session, caso, "1.1.1.1")
    await caso_service.transicionar(db_session, caso, StatusCaso.AGUARDANDO_PAGAMENTO)
    await caso_service.transicionar(db_session, caso, StatusCaso.NA_FILA)
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/cancelar", headers=_paciente(est, cliente))
    assert r.status_code == 409


async def test_consentimento_via_api(async_client, db_session):
    from datetime import UTC, datetime

    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    await caso_service.salvar_config(db_session, est.id, ModalidadeCaso.ASSINCRONA, True, 9990, 24, "7")
    caso = await caso_service.criar_caso(db_session, cliente, ModalidadeCaso.ASSINCRONA)
    h = _paciente(est, cliente)
    antes = await async_client.post(f"/v1/paciente/casos/{caso.id}/consentimento", headers=h)
    assert antes.status_code == 409
    caso.triagem_aprovada_em = datetime.now(UTC)
    await db_session.flush()
    r = await async_client.post(f"/v1/paciente/casos/{caso.id}/consentimento", headers=h)
    assert r.status_code == 200
    assert r.json()["consentimento_termo_versao"] == "7" and r.json()["consentimento_em"]


# ── Equipe lê caso ───────────────────────────────────────────────────────────

async def test_equipe_le_caso_da_propria_unidade_e_404_em_outra(async_client, db_session):
    a = await criar_estabelecimento(db_session)
    b = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, a)
    await caso_service.salvar_config(db_session, a.id, ModalidadeCaso.CHAT, True, 14990, 1, "1")
    caso = await caso_service.criar_caso(db_session, cliente, ModalidadeCaso.CHAT)
    r = await async_client.get(f"/v1/casos/{caso.id}", headers=cabecalho(a, "RECEPCIONISTA"))
    assert r.status_code == 200
    assert r.json()["cliente_nome"] == cliente.nome
    assert "cpf" not in r.text and cliente.cpf not in r.text
    assert (await async_client.get(f"/v1/casos/{caso.id}", headers=cabecalho(b))).status_code == 404
    assert (await async_client.get(f"/v1/casos/{caso.id}", headers=_paciente(a, cliente))).status_code == 403
