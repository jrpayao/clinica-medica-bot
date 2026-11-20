"""T164 — isolamento de tenant por id.

Equipe da unidade A nunca lê nem altera dado da unidade B pelo id: resposta 404 (não vaza a
existência) e nada muda no banco. Banco real com rollback ao final.
"""

from dataclasses import dataclass
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import select

from app.models.atendimento import Atendimento
from app.models.cliente import Cliente
from app.models.cliente_convenio import ClienteConvenio
from app.models.convenio import Convenio
from app.models.convenio_plano import ConvenioPlano
from app.models.especialidade import Especialidade
from app.models.fila_espera import FilaEspera
from app.models.profissional import Profissional
from app.models.slot import Slot, SlotStatus
from app.models.tipo_atendimento import TipoAtendimento
from app.models.usuario import Usuario, UsuarioRole
from tests.fabrica import (
    cabecalho,
    criar_atendimento,
    criar_cliente,
    criar_convenio,
    criar_especialidade,
    criar_estabelecimento,
    criar_profissional,
    criar_slot,
)


@dataclass
class Mundo:
    """Duas unidades; o que tem sufixo `_b` pertence à unidade B e A não pode tocar."""

    est_a: object
    est_b: object
    ha: dict  # cabeçalho do admin da unidade A
    esp_a: Especialidade
    esp_b: Especialidade
    prof_a: Profissional
    prof_b: Profissional
    cli_a: Cliente
    cli_b: Cliente
    conv_a: Convenio
    conv_b: Convenio
    plano_b: ConvenioPlano
    cc_b: ClienteConvenio
    tipo_a: TipoAtendimento
    tipo_b: TipoAtendimento
    slot_a: Slot
    slot_b: Slot
    atend_b: Atendimento
    fila_b: FilaEspera
    usuario_b: Usuario


@pytest.fixture
async def mundo(db_session) -> Mundo:
    a = await criar_estabelecimento(db_session, nome="Unidade A")
    b = await criar_estabelecimento(db_session, nome="Unidade B")
    esp_a = await criar_especialidade(db_session, a)
    esp_b = await criar_especialidade(db_session, b)
    prof_a = await criar_profissional(db_session, a, esp_a)
    prof_b = await criar_profissional(db_session, b, esp_b, nome="Dr. Bruno")
    cli_a = await criar_cliente(db_session, a)
    cli_b = await criar_cliente(db_session, b, nome="Joana B")
    conv_a = await criar_convenio(db_session, a, "Amil A")
    conv_b = await criar_convenio(db_session, b, "Amil B")
    plano_b = ConvenioPlano(convenio_id=conv_b.id, nome="Plano B")
    tipo_a = TipoAtendimento(estabelecimento_id=a.id, nome="Consulta A", duracao_min=30)
    tipo_b = TipoAtendimento(estabelecimento_id=b.id, nome="Consulta B", duracao_min=30)
    db_session.add_all([plano_b, tipo_a, tipo_b])
    await db_session.flush()
    cc_b = ClienteConvenio(
        cliente_id=cli_b.id, convenio_id=conv_b.id, plano_id=plano_b.id, numero_carteirinha="B-123"
    )
    db_session.add(cc_b)
    slot_a = await criar_slot(db_session, a, prof_a)
    slot_b = await criar_slot(db_session, b, prof_b)
    slot_b2 = await criar_slot(db_session, b, prof_b)
    atend_b = await criar_atendimento(db_session, slot_b2, cli_b, prof_b)
    fila_b = FilaEspera(cliente_id=cli_b.id, estabelecimento_id=b.id)
    usuario_b = Usuario(
        nome="Recepção B",
        email=f"rec-b-{b.id}@teste.com",
        senha_hash="x",
        role=UsuarioRole.RECEPCIONISTA,
        estabelecimento_id=b.id,
        ativo=True,
    )
    db_session.add_all([fila_b, usuario_b])
    await db_session.flush()
    return Mundo(
        a, b, cabecalho(a), esp_a, esp_b, prof_a, prof_b, cli_a, cli_b, conv_a, conv_b, plano_b, cc_b,
        tipo_a, tipo_b, slot_a, slot_b, atend_b, fila_b, usuario_b,
    )


# (nome, método, caminho, corpo) — caminho e corpo são funções do mundo.
CASOS = [
    # Convênios e planos
    ("convenio PATCH", "PATCH", lambda m: f"/v1/convenios/{m.conv_b.id}", lambda m: {"nome": "Invadido"}),
    ("planos GET", "GET", lambda m: f"/v1/convenios/{m.conv_b.id}/planos", None),
    ("plano POST", "POST", lambda m: f"/v1/convenios/{m.conv_b.id}/planos", lambda m: {"nome": "Intruso"}),
    (
        "plano PATCH",
        "PATCH",
        lambda m: f"/v1/convenios/{m.conv_b.id}/planos/{m.plano_b.id}",
        lambda m: {"nome": "Invadido"},
    ),
    (
        "plano PATCH com convênio da própria unidade",
        "PATCH",
        lambda m: f"/v1/convenios/{m.conv_a.id}/planos/{m.plano_b.id}",
        lambda m: {"nome": "Invadido"},
    ),
    # Carteirinhas
    ("carteirinhas GET", "GET", lambda m: f"/v1/clientes/{m.cli_b.id}/convenios", None),
    (
        "carteirinha POST em cliente de B",
        "POST",
        lambda m: f"/v1/clientes/{m.cli_b.id}/convenios",
        lambda m: {"convenio_id": m.conv_b.id, "numero_carteirinha": "X-1"},
    ),
    (
        "carteirinha POST com convênio de B em cliente de A",
        "POST",
        lambda m: f"/v1/clientes/{m.cli_a.id}/convenios",
        lambda m: {"convenio_id": m.conv_b.id, "numero_carteirinha": "X-2"},
    ),
    (
        "carteirinha POST com plano de B",
        "POST",
        lambda m: f"/v1/clientes/{m.cli_a.id}/convenios",
        lambda m: {"convenio_id": m.conv_a.id, "plano_id": m.plano_b.id, "numero_carteirinha": "X-3"},
    ),
    (
        "carteirinha PATCH",
        "PATCH",
        lambda m: f"/v1/clientes/{m.cli_b.id}/convenios/{m.cc_b.id}",
        lambda m: {"numero_carteirinha": "INVADIDA"},
    ),
    (
        "carteirinha PATCH via cliente de A",
        "PATCH",
        lambda m: f"/v1/clientes/{m.cli_a.id}/convenios/{m.cc_b.id}",
        lambda m: {"numero_carteirinha": "INVADIDA"},
    ),
    # Catálogo
    ("tipo PATCH", "PATCH", lambda m: f"/v1/tipo-atendimentos/{m.tipo_b.id}", lambda m: {"nome": "Invadido"}),
    ("tipo profissionais GET", "GET", lambda m: f"/v1/tipo-atendimentos/{m.tipo_b.id}/profissionais", None),
    ("vínculo GET", "GET", lambda m: f"/v1/profissionais/{m.prof_b.id}/tipo-atendimentos", None),
    (
        "vínculo POST profissional de B",
        "POST",
        lambda m: f"/v1/profissionais/{m.prof_b.id}/tipo-atendimentos/{m.tipo_b.id}",
        None,
    ),
    (
        "vínculo POST tipo de B em profissional de A",
        "POST",
        lambda m: f"/v1/profissionais/{m.prof_a.id}/tipo-atendimentos/{m.tipo_b.id}",
        None,
    ),
    (
        "vínculo DELETE",
        "DELETE",
        lambda m: f"/v1/profissionais/{m.prof_b.id}/tipo-atendimentos/{m.tipo_b.id}",
        None,
    ),
    # Profissionais
    ("profissional GET", "GET", lambda m: f"/v1/profissionais/{m.prof_b.id}", None),
    ("profissional PATCH", "PATCH", lambda m: f"/v1/profissionais/{m.prof_b.id}", lambda m: {"nome": "Invadido"}),
    ("profissional DELETE", "DELETE", lambda m: f"/v1/profissionais/{m.prof_b.id}", None),
    (
        "profissional slots POST",
        "POST",
        lambda m: f"/v1/profissionais/{m.prof_b.id}/slots",
        lambda m: {"data_inicio": "2030-01-07", "data_fim": "2030-01-07", "hora_inicio": "08:00", "hora_fim": "10:00"},
    ),
    # Agendamento com referências de outra unidade
    (
        "agendar com cliente de B",
        "POST",
        lambda m: "/v1/agenda/atendimentos",
        lambda m: {
            "slot_id": m.slot_a.id, "cliente_id": m.cli_b.id,
            "profissional_id": m.prof_a.id, "especialidade_id": m.esp_a.id,
        },
    ),
    (
        "agendar com profissional de B",
        "POST",
        lambda m: "/v1/agenda/atendimentos",
        lambda m: {
            "slot_id": m.slot_a.id, "cliente_id": m.cli_a.id,
            "profissional_id": m.prof_b.id, "especialidade_id": m.esp_a.id,
        },
    ),
    (
        "agendar com especialidade de B",
        "POST",
        lambda m: "/v1/agenda/atendimentos",
        lambda m: {
            "slot_id": m.slot_a.id, "cliente_id": m.cli_a.id,
            "profissional_id": m.prof_a.id, "especialidade_id": m.esp_b.id,
        },
    ),
    (
        "agendar com carteirinha de B",
        "POST",
        lambda m: "/v1/agenda/atendimentos",
        lambda m: {
            "slot_id": m.slot_a.id, "cliente_id": m.cli_a.id, "profissional_id": m.prof_a.id,
            "especialidade_id": m.esp_a.id, "cliente_convenio_id": m.cc_b.id,
        },
    ),
    (
        "agendar slot de B",
        "POST",
        lambda m: "/v1/agenda/atendimentos",
        lambda m: {
            "slot_id": m.slot_b.id, "cliente_id": m.cli_a.id,
            "profissional_id": m.prof_a.id, "especialidade_id": m.esp_a.id,
        },
    ),
    # Rotas que já filtravam pela unidade (regressão)
    ("especialidade GET", "GET", lambda m: f"/v1/especialidades/{m.esp_b.id}", None),
    ("especialidade PATCH", "PATCH", lambda m: f"/v1/especialidades/{m.esp_b.id}", lambda m: {"nome": "Invadida"}),
    ("especialidade DELETE", "DELETE", lambda m: f"/v1/especialidades/{m.esp_b.id}", None),
    ("cliente GET", "GET", lambda m: f"/v1/clientes/{m.cli_b.id}", None),
    ("cliente PATCH", "PATCH", lambda m: f"/v1/clientes/{m.cli_b.id}", lambda m: {"nome": "Invadido"}),
    ("atendimento GET", "GET", lambda m: f"/v1/agenda/atendimentos/{m.atend_b.id}", None),
    (
        "atendimento cancelar",
        "PATCH",
        lambda m: f"/v1/agenda/atendimentos/{m.atend_b.id}/cancelar",
        lambda m: {"motivo": "Invasão"},
    ),
    (
        "recepção status",
        "PATCH",
        lambda m: f"/v1/recepcao/atendimentos/{m.atend_b.id}/status",
        lambda m: {"status_novo": "CONFIRMADA"},
    ),
    ("fila DELETE", "DELETE", lambda m: f"/v1/fila-espera/{m.fila_b.id}", None),
    ("usuário PATCH", "PATCH", lambda m: f"/v1/admin/usuarios/{m.usuario_b.id}", lambda m: {"ativo": False}),
]


@pytest.mark.parametrize(("nome", "metodo", "caminho", "corpo"), CASOS, ids=[c[0] for c in CASOS])
async def test_unidade_a_nao_alcanca_id_da_unidade_b(db_session, async_client, mundo, nome, metodo, caminho, corpo):
    antes = await _fotografia(db_session, mundo)

    resposta = await async_client.request(
        metodo, caminho(mundo), headers=mundo.ha, json=corpo(mundo) if corpo else None
    )

    assert resposta.status_code == 404, f"{nome}: {resposta.status_code} {resposta.text}"
    assert await _fotografia(db_session, mundo) == antes, f"{nome}: o banco mudou"


async def _fotografia(db, m: Mundo) -> dict:
    """Estado do que pertence a B e contagens globais, para provar que nada mudou."""
    from app.models.tipo_atendimento import profissional_tipo_atendimentos

    resultado = {}
    for chave, modelo, campos in [
        ("conv_b", Convenio, ("nome", "ativo")),
        ("plano_b", ConvenioPlano, ("nome", "ativo")),
        ("cc_b", ClienteConvenio, ("numero_carteirinha", "ativo")),
        ("tipo_b", TipoAtendimento, ("nome", "ativo")),
        ("prof_b", Profissional, ("nome", "ativo")),
        ("esp_b", Especialidade, ("nome", "ativo")),
        ("cli_b", Cliente, ("nome",)),
        ("usuario_b", Usuario, ("ativo",)),
        ("atend_b", Atendimento, ("status",)),
        ("slot_b", Slot, ("status",)),
        ("slot_a", Slot, ("status",)),
    ]:
        objeto = await db.get(modelo, getattr(m, chave).id, populate_existing=True)
        resultado[chave] = tuple(getattr(objeto, c) for c in campos)
    for nome, coluna in [
        ("carteirinhas", ClienteConvenio.id),
        ("planos", ConvenioPlano.id),
        ("atendimentos", Atendimento.id),
        ("slots", Slot.id),
        ("fila", FilaEspera.id),
        ("vinculos_tipo", profissional_tipo_atendimentos.c.tipo_atendimento_id),
    ]:
        resultado[nome] = len((await db.execute(select(coluna))).all())
    return resultado


async def test_dentro_da_propria_unidade_continua_funcionando(db_session, async_client, mundo):
    """Contraprova: o filtro por unidade não pode quebrar o uso normal."""
    r = await async_client.patch(f"/v1/convenios/{mundo.conv_a.id}", headers=mundo.ha, json={"nome": "Novo"})
    assert r.status_code == 200 and r.json()["nome"] == "Novo"

    r = await async_client.post(
        f"/v1/convenios/{mundo.conv_a.id}/planos", headers=mundo.ha, json={"nome": "Premium"}
    )
    assert r.status_code == 201
    plano_id = r.json()["id"]
    r = await async_client.patch(
        f"/v1/convenios/{mundo.conv_a.id}/planos/{plano_id}", headers=mundo.ha, json={"nome": "Premium 2"}
    )
    assert r.status_code == 200
    assert len((await async_client.get(f"/v1/convenios/{mundo.conv_a.id}/planos", headers=mundo.ha)).json()) == 1

    r = await async_client.post(
        f"/v1/clientes/{mundo.cli_a.id}/convenios",
        headers=mundo.ha,
        json={"convenio_id": mundo.conv_a.id, "plano_id": plano_id, "numero_carteirinha": "A-1"},
    )
    assert r.status_code == 201
    cc_id = r.json()["id"]
    r = await async_client.patch(
        f"/v1/clientes/{mundo.cli_a.id}/convenios/{cc_id}", headers=mundo.ha, json={"numero_carteirinha": "A-2"}
    )
    assert r.status_code == 200

    r = await async_client.patch(
        f"/v1/tipo-atendimentos/{mundo.tipo_a.id}", headers=mundo.ha, json={"nome": "Retorno"}
    )
    assert r.status_code == 200
    base = f"/v1/profissionais/{mundo.prof_a.id}/tipo-atendimentos"
    assert (await async_client.post(f"{base}/{mundo.tipo_a.id}", headers=mundo.ha)).status_code == 204
    assert [t["id"] for t in (await async_client.get(base, headers=mundo.ha)).json()] == [mundo.tipo_a.id]
    lista = await async_client.get(f"/v1/tipo-atendimentos/{mundo.tipo_a.id}/profissionais", headers=mundo.ha)
    assert lista.json() == [mundo.prof_a.id]
    assert (await async_client.delete(f"{base}/{mundo.tipo_a.id}", headers=mundo.ha)).status_code == 204

    r = await async_client.patch(f"/v1/profissionais/{mundo.prof_a.id}", headers=mundo.ha, json={"nome": "Dra. Nova"})
    assert r.status_code == 200 and r.json()["nome"] == "Dra. Nova"

    r = await async_client.post(
        "/v1/agenda/atendimentos",
        headers=mundo.ha,
        json={
            "slot_id": mundo.slot_a.id, "cliente_id": mundo.cli_a.id, "profissional_id": mundo.prof_a.id,
            "especialidade_id": mundo.esp_a.id, "cliente_convenio_id": cc_id,
        },
    )
    assert r.status_code == 201, r.text


async def test_desativar_profissional_so_afeta_a_propria_unidade(db_session, async_client, mundo):
    """Profissional que atende nas duas unidades: A desativa o vínculo dela, B segue atendendo."""
    from app.models.profissional_estabelecimento import ProfissionalEstabelecimento

    db_session.add(ProfissionalEstabelecimento(profissional_id=mundo.prof_a.id, estabelecimento_id=mundo.est_b.id))
    await db_session.flush()

    r = await async_client.delete(f"/v1/profissionais/{mundo.prof_a.id}", headers=mundo.ha)
    assert r.status_code == 200

    hb = cabecalho(mundo.est_b)
    lista_b = await async_client.get("/v1/profissionais/", headers=hb)
    assert mundo.prof_a.id in [p["id"] for p in lista_b.json()]
    lista_a = await async_client.get("/v1/profissionais/", headers=mundo.ha)
    assert mundo.prof_a.id not in [p["id"] for p in lista_a.json()]


async def test_agendar_com_slot_de_outro_profissional_e_recusado(db_session, async_client, mundo):
    outro = await criar_profissional(db_session, mundo.est_a, mundo.esp_a, nome="Dr. Outro")
    r = await async_client.post(
        "/v1/agenda/atendimentos",
        headers=mundo.ha,
        json={
            "slot_id": mundo.slot_a.id, "cliente_id": mundo.cli_a.id,
            "profissional_id": outro.id, "especialidade_id": mundo.esp_a.id,
        },
    )
    assert r.status_code == 404
    await db_session.refresh(mundo.slot_a)
    assert mundo.slot_a.status == SlotStatus.DISPONIVEL


# ── RAG ──────────────────────────────────────────────────────────────────────


async def _embeddings_falsos(textos):
    return [[0.1] * 768 for _ in textos]


async def test_rag_ingestao_grava_a_unidade_no_payload(async_client, mundo):
    cliente_qdrant = MagicMock()
    with (
        patch("app.api.v1.endpoints.rag.get_qdrant_client", return_value=cliente_qdrant),
        patch("app.api.v1.endpoints.rag._gerar_embeddings", _embeddings_falsos),
    ):
        r = await async_client.post(
            "/v1/rag/documentos",
            headers=mundo.ha,
            data={"titulo": "Protocolo", "documento_id": "doc-1", "texto": "Texto do protocolo " * 20},
        )
    assert r.status_code == 201, r.text
    pontos = cliente_qdrant.upsert.call_args[1]["points"]
    assert pontos and all(p.payload["estabelecimento_id"] == mundo.est_a.id for p in pontos)


async def test_rag_mesmo_documento_em_unidades_diferentes_nao_se_sobrescreve(async_client, mundo):
    """O id do ponto inclui a unidade: o doc-1 de B não substitui o doc-1 de A."""
    ids = {}
    for rotulo, cab in (("a", mundo.ha), ("b", cabecalho(mundo.est_b))):
        cliente_qdrant = MagicMock()
        with (
            patch("app.api.v1.endpoints.rag.get_qdrant_client", return_value=cliente_qdrant),
            patch("app.api.v1.endpoints.rag._gerar_embeddings", _embeddings_falsos),
        ):
            await async_client.post(
                "/v1/rag/documentos", headers=cab, data={"titulo": "T", "documento_id": "doc-1", "texto": "abc " * 30}
            )
        ids[rotulo] = {p.id for p in cliente_qdrant.upsert.call_args[1]["points"]}
    assert ids["a"].isdisjoint(ids["b"])


@pytest.mark.parametrize("role", ["RECEPCIONISTA", "MEDICO", "PACIENTE_EXTERNO"])
async def test_rag_ingestao_exige_admin(async_client, mundo, role):
    r = await async_client.post(
        "/v1/rag/documentos",
        headers=cabecalho(mundo.est_a, role=role),
        data={"titulo": "T", "documento_id": "d", "texto": "x"},
    )
    assert r.status_code == 403


async def test_rag_health_exige_autenticacao(async_client):
    assert (await async_client.get("/v1/rag/health")).status_code in (401, 403)


async def test_rag_health_nao_vaza_detalhe_interno(async_client, mundo):
    cliente_qdrant = MagicMock()
    cliente_qdrant.collection_exists.side_effect = RuntimeError("connect to http://10.0.0.5:6333 refused")
    with patch("app.api.v1.endpoints.rag.get_qdrant_client", return_value=cliente_qdrant):
        r = await async_client.get("/v1/rag/health", headers=mundo.ha)
    assert r.status_code == 200
    assert "10.0.0.5" not in r.text and "erro" not in r.json()


async def test_rag_health_recusa_perfil_sem_gestao(async_client, mundo):
    r = await async_client.get("/v1/rag/health", headers=cabecalho(mundo.est_a, role="PACIENTE_EXTERNO"))
    assert r.status_code == 403


async def test_rag_embeddings_leem_a_url_das_configuracoes(monkeypatch):
    from app.api.v1.endpoints import rag
    from app.core.config import settings

    monkeypatch.setattr(settings, "ollama_base_url", "http://ollama.interno:9999")
    capturado = {}

    class Falso:
        def __init__(self, **kw):
            capturado.update(kw)

        async def aembed_documents(self, textos):
            return [[0.0] for _ in textos]

    with patch("langchain_ollama.OllamaEmbeddings", Falso):
        await rag._gerar_embeddings(["x"])
    assert capturado["base_url"] == "http://ollama.interno:9999"
