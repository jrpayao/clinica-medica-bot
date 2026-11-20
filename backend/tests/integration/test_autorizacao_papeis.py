"""T163 — autorização por papel nas rotas de equipe e área própria do paciente.

Banco real (rollback ao final). O token do paciente (PACIENTE_EXTERNO) não pode tocar rotas de equipe.
"""

from datetime import date, time, timedelta
from unittest.mock import patch

import pytest

from app.models.atendimento import AtendimentoStatus, MotivoCancelamento
from app.models.slot import SlotStatus
from tests.fabrica import (
    RedisFalso,
    cabecalho,
    criar_atendimento,
    criar_cliente,
    criar_especialidade,
    criar_estabelecimento,
    criar_profissional,
    criar_slot,
)

HOJE = date.today().isoformat()

# (método, caminho, corpo) — rotas de equipe que antes aceitavam qualquer token com estabelecimento_id
ROTAS_DE_EQUIPE = [
    ("GET", f"/v1/agenda/slots/dia/{HOJE}", None),
    ("GET", "/v1/agenda/disponivel", None),
    ("POST", "/v1/agenda/atendimentos", {"slot_id": 1, "cliente_id": 1, "profissional_id": 1, "especialidade_id": 1}),
    ("PATCH", "/v1/agenda/atendimentos/1/cancelar", {"motivo": "Desistência"}),
    ("GET", "/v1/agenda/atendimentos/1", None),
    ("GET", "/v1/agenda/atendimentos/cliente/1", None),
    ("GET", "/v1/clientes/", None),
    ("GET", "/v1/clientes/1", None),
    ("POST", "/v1/clientes/", {"nome": "Fulano de Tal", "cpf": "52998224725", "telefone": "11999990000"}),
    ("PATCH", "/v1/clientes/1", {"nome": "Outro Nome"}),
    ("GET", "/v1/especialidades/", None),
    ("GET", "/v1/especialidades/1", None),
    ("GET", "/v1/profissionais/", None),
    ("GET", "/v1/profissionais/1", None),
    ("GET", "/v1/licenca/minha", None),
]


@pytest.mark.parametrize(("metodo", "caminho", "corpo"), ROTAS_DE_EQUIPE)
async def test_paciente_externo_nao_acessa_rota_de_equipe(db_session, async_client, metodo, caminho, corpo):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    headers = cabecalho(est, role="PACIENTE_EXTERNO", cliente_id=cliente.id)

    resposta = await async_client.request(metodo, caminho, headers=headers, json=corpo)

    assert resposta.status_code == 403, resposta.text


@pytest.mark.parametrize("role", ["ADMIN_ESTABELECIMENTO", "RECEPCIONISTA"])
@pytest.mark.parametrize(
    "caminho",
    [
        f"/v1/agenda/slots/dia/{HOJE}",
        "/v1/agenda/disponivel",
        "/v1/clientes/",
        "/v1/especialidades/",
        "/v1/profissionais/",
        "/v1/licenca/minha",
    ],
)
async def test_equipe_continua_com_acesso(db_session, async_client, role, caminho):
    est = await criar_estabelecimento(db_session)

    resposta = await async_client.get(caminho, headers=cabecalho(est, role=role))

    assert resposta.status_code == 200, resposta.text


@pytest.mark.parametrize("caminho", [f"/v1/agenda/slots/dia/{HOJE}", "/v1/agenda/disponivel", "/v1/especialidades/"])
async def test_medico_continua_com_acesso_a_agenda(db_session, async_client, caminho):
    est = await criar_estabelecimento(db_session)
    esp = await criar_especialidade(db_session, est)
    prof = await criar_profissional(db_session, est, esp)

    resposta = await async_client.get(caminho, headers=cabecalho(est, role="MEDICO", profissional_id=prof.id))

    assert resposta.status_code == 200, resposta.text


async def test_medico_segue_sem_acesso_ao_cadastro_de_clientes(db_session, async_client):
    est = await criar_estabelecimento(db_session)
    esp = await criar_especialidade(db_session, est)
    prof = await criar_profissional(db_session, est, esp)

    resposta = await async_client.get("/v1/clientes/1", headers=cabecalho(est, role="MEDICO", profissional_id=prof.id))

    assert resposta.status_code == 403


# ── Área própria do paciente ────────────────────────────────────────────────


async def _cenario(db_session):
    est = await criar_estabelecimento(db_session)
    esp = await criar_especialidade(db_session, est, nome="Cardiologia")
    prof = await criar_profissional(db_session, est, esp, nome="Dra. Ana Lima")
    cliente = await criar_cliente(db_session, est)
    return est, esp, prof, cliente


def _paciente(est, cliente) -> dict:
    return cabecalho(est, role="PACIENTE_EXTERNO", cliente_id=cliente.id)


async def test_lista_so_os_atendimentos_do_proprio_paciente_com_proximos_primeiro(db_session, async_client):
    est, _, prof, cliente = await _cenario(db_session)
    outro = await criar_cliente(db_session, est, nome="Outra Pessoa")
    longe = await criar_atendimento(db_session, await criar_slot(db_session, est, prof, dias=9), cliente, prof)
    perto = await criar_atendimento(db_session, await criar_slot(db_session, est, prof, dias=2), cliente, prof)
    passado = await criar_atendimento(
        db_session, await criar_slot(db_session, est, prof, dias=-5), cliente, prof, status=AtendimentoStatus.REALIZADA
    )
    alheio = await criar_atendimento(db_session, await criar_slot(db_session, est, prof, dias=3), outro, prof)

    resposta = await async_client.get("/v1/paciente/atendimentos", headers=_paciente(est, cliente))

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert [a["id"] for a in corpo] == [perto.id, longe.id, passado.id]
    assert alheio.id not in [a["id"] for a in corpo]
    primeiro = corpo[0]
    assert primeiro["data"] == (date.today() + timedelta(days=2)).isoformat()
    assert primeiro["hora_inicio"] and primeiro["hora_fim"]
    assert primeiro["profissional_nome"] == "Dra. Ana Lima"
    assert primeiro["especialidade_nome"] == "Cardiologia"
    assert primeiro["modalidade"] == "PRESENCIAL"
    assert primeiro["status"] == "AGENDADA"
    assert primeiro["pode_cancelar"] is True
    assert corpo[2]["pode_cancelar"] is False


async def test_lista_nao_mostra_atendimento_de_outra_unidade(db_session, async_client):
    est, _, prof, cliente = await _cenario(db_session)
    outra = await criar_estabelecimento(db_session)
    esp2 = await criar_especialidade(db_session, outra)
    prof2 = await criar_profissional(db_session, outra, esp2)
    cliente2 = await criar_cliente(db_session, outra)
    await criar_atendimento(db_session, await criar_slot(db_session, outra, prof2), cliente2, prof2)

    resposta = await async_client.get("/v1/paciente/atendimentos", headers=_paciente(est, cliente))

    assert resposta.json() == []


async def test_rotas_do_paciente_negam_equipe_e_exigem_token(db_session, async_client):
    est, *_ = await _cenario(db_session)

    equipe = await async_client.get("/v1/paciente/atendimentos", headers=cabecalho(est, role="RECEPCIONISTA"))
    anonimo = await async_client.get("/v1/paciente/atendimentos")

    assert equipe.status_code == 403
    assert anonimo.status_code in (401, 403)


async def test_cancela_o_proprio_atendimento(db_session, async_client):
    est, _, prof, cliente = await _cenario(db_session)
    slot = await criar_slot(db_session, est, prof)
    atendimento = await criar_atendimento(db_session, slot, cliente, prof)

    with patch("app.api.v1.endpoints.paciente.get_redis_client", return_value=RedisFalso()):
        resposta = await async_client.post(
            f"/v1/paciente/atendimentos/{atendimento.id}/cancelar",
            json={"motivo": "Não poderei comparecer"},
            headers=_paciente(est, cliente),
        )

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["status"] == "CANCELADA"
    assert resposta.json()["pode_cancelar"] is False
    assert atendimento.motivo_cancelamento == MotivoCancelamento.PACIENTE
    assert slot.status == SlotStatus.DISPONIVEL


async def test_nao_cancela_atendimento_de_outro_paciente(db_session, async_client):
    est, _, prof, cliente = await _cenario(db_session)
    outro = await criar_cliente(db_session, est, nome="Outra Pessoa")
    slot = await criar_slot(db_session, est, prof)
    alheio = await criar_atendimento(db_session, slot, outro, prof)

    resposta = await async_client.post(
        f"/v1/paciente/atendimentos/{alheio.id}/cancelar",
        json={"motivo": "Tentativa indevida"},
        headers=_paciente(est, cliente),
    )

    assert resposta.status_code == 404
    assert alheio.status == AtendimentoStatus.AGENDADA
    assert slot.status == SlotStatus.AGENDADO


async def test_nao_cancela_atendimento_inexistente(db_session, async_client):
    est, _, _, cliente = await _cenario(db_session)

    resposta = await async_client.post(
        "/v1/paciente/atendimentos/99999999/cancelar", json={"motivo": "Qualquer"}, headers=_paciente(est, cliente)
    )

    assert resposta.status_code == 404


@pytest.mark.parametrize("status_atual", [AtendimentoStatus.CANCELADA, AtendimentoStatus.PRESENTE, AtendimentoStatus.REALIZADA])
async def test_nao_cancela_atendimento_fora_de_estado_cancelavel(db_session, async_client, status_atual):
    est, _, prof, cliente = await _cenario(db_session)
    slot = await criar_slot(db_session, est, prof, hora=time(9, 0))
    atendimento = await criar_atendimento(db_session, slot, cliente, prof, status=status_atual)

    resposta = await async_client.post(
        f"/v1/paciente/atendimentos/{atendimento.id}/cancelar",
        json={"motivo": "Desistência"},
        headers=_paciente(est, cliente),
    )

    assert resposta.status_code == 409
    assert atendimento.status == status_atual


async def test_cancelamento_exige_motivo(db_session, async_client):
    est, _, prof, cliente = await _cenario(db_session)
    atendimento = await criar_atendimento(db_session, await criar_slot(db_session, est, prof), cliente, prof)

    resposta = await async_client.post(
        f"/v1/paciente/atendimentos/{atendimento.id}/cancelar", json={}, headers=_paciente(est, cliente)
    )

    assert resposta.status_code == 422


async def test_nao_cancela_consulta_que_ja_passou(db_session, async_client):
    est, _, prof, cliente = await _cenario(db_session)
    slot = await criar_slot(db_session, est, prof, data=date.today() - timedelta(days=1), hora=time(9, 0))
    atendimento = await criar_atendimento(db_session, slot, cliente, prof)

    resposta = await async_client.post(
        f"/v1/paciente/atendimentos/{atendimento.id}/cancelar",
        json={"motivo": "Desistência"},
        headers=_paciente(est, cliente),
    )

    assert resposta.status_code == 409
    assert atendimento.status == AtendimentoStatus.AGENDADA


async def test_nao_cancela_consulta_que_ja_comecou(db_session, async_client):
    """Início há 10 minutos, no relógio da unidade: já é da recepção."""

    from app.core.tempo import agora_local

    est, _, prof, cliente = await _cenario(db_session)
    inicio = agora_local(est.timezone) - timedelta(minutes=10)
    if inicio.date() != agora_local(est.timezone).date():
        pytest.skip("Perto da meia-noite: o início cairia no dia anterior")
    slot = await criar_slot(db_session, est, prof, data=inicio.date(), hora=time(inicio.hour, inicio.minute))
    atendimento = await criar_atendimento(db_session, slot, cliente, prof)

    resposta = await async_client.post(
        f"/v1/paciente/atendimentos/{atendimento.id}/cancelar",
        json={"motivo": "Desistência"},
        headers=_paciente(est, cliente),
    )

    assert resposta.status_code == 409
    assert atendimento.status == AtendimentoStatus.AGENDADA


async def test_pode_cancelar_usa_o_relogio_da_unidade(db_session, async_client):
    """O servidor roda em UTC: a conta de 'já passou' é no fuso da unidade, não no do servidor."""
    from datetime import datetime
    from unittest.mock import patch as _patch

    est, _, prof, cliente = await _cenario(db_session)
    slot = await criar_slot(db_session, est, prof, data=date(2030, 6, 1), hora=time(9, 0))
    await criar_atendimento(db_session, slot, cliente, prof)

    # Relógio da unidade 1h antes da consulta: dá para cancelar, mesmo que o relógio do servidor diga outra coisa.
    with _patch("app.api.v1.endpoints.paciente.agora_local", return_value=datetime(2030, 6, 1, 8, 0)):
        antes = await async_client.get("/v1/paciente/atendimentos", headers=_paciente(est, cliente))
    with _patch("app.api.v1.endpoints.paciente.agora_local", return_value=datetime(2030, 6, 1, 9, 30)):
        depois = await async_client.get("/v1/paciente/atendimentos", headers=_paciente(est, cliente))

    assert antes.json()[0]["pode_cancelar"] is True
    assert depois.json()[0]["pode_cancelar"] is False
