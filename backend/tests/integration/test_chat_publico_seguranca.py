"""T167 — chat publico: sem sequestro de cadastro, limites de taxa/tamanho/tempo e lock por sessao."""

import asyncio
from unittest.mock import patch

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.atendimento import Atendimento
from app.models.cliente import Cliente
from app.models.fila_espera import FilaEspera
from app.services.ia import limites_chat
from app.services.ia.chat_service import RESPOSTA_ENTRAR_NA_FILA, ChatService
from app.services.ia.state_machine import ChatEstado
from tests.fabrica import (
    RedisFalso,
    criar_cliente,
    criar_especialidade,
    criar_estabelecimento,
    criar_profissional,
    criar_slot,
    cpf_valido,
)
from tests.integration.test_diferenciais import ModeloFalso, _agendar_pelo_chat, _conversar, _unidade


# ── Cadastro existente nao pode ser alterado nem revelado ───────────────────

async def test_agendar_com_cpf_de_paciente_cadastrado_nao_altera_nem_revela_o_contato(db_session):
    est, _, _, slot = await _unidade(db_session)
    vitima = await criar_cliente(
        db_session, est, nome="Beatriz Vitima", telefone="11911112222", email="beatriz@real.com"
    )

    _, respostas = await _agendar_pelo_chat(
        db_session, RedisFalso(), est, slot, vitima.cpf, nome="Invasor"
    )

    texto_cpf = respostas[5]["resposta"].lower()
    assert "beatriz" not in texto_cpf and "cadastro" not in texto_cpf  # nao confirma nem cumprimenta
    assert "PROTO-" in respostas[-1]["resposta"]
    assert "98888-7777" not in respostas[-1]["resposta"]  # lembrete vai para o contato registrado
    await db_session.refresh(vitima)
    assert (vitima.telefone, vitima.email, vitima.nome) == ("11911112222", "beatriz@real.com", "Beatriz Vitima")
    atendimento = (await db_session.execute(select(Atendimento).where(Atendimento.slot_id == slot.id))).scalar_one()
    assert atendimento.cliente_id == vitima.id


async def test_fila_com_cpf_de_paciente_cadastrado_nao_troca_o_telefone(db_session):
    est, _, _, _ = await _unidade(db_session, com_slot=False)
    vitima = await criar_cliente(db_session, est, nome="Beatriz Vitima", telefone="11911112222")

    _, respostas = await _conversar(
        db_session, RedisFalso(), est,
        ["oi", "Invasor", "particular", "Sinto palpitação quando subo escada",
         RESPOSTA_ENTRAR_NA_FILA, vitima.cpf, "(11) 97777-6666"],
    )

    assert respostas[-1]["estado"] == ChatEstado.FINALIZADO
    assert "97777" not in respostas[-1]["resposta"] and "Beatriz" not in respostas[-1]["resposta"]
    await db_session.refresh(vitima)
    assert vitima.telefone == "11911112222"
    entrada = (await db_session.execute(select(FilaEspera).where(FilaEspera.cliente_id == vitima.id))).scalar_one()
    assert entrada is not None


async def test_paciente_novo_continua_sendo_cadastrado_com_o_contato_informado(db_session):
    est, _, _, slot = await _unidade(db_session)
    cpf = cpf_valido()

    await _agendar_pelo_chat(db_session, RedisFalso(), est, slot, cpf)

    novo = (await db_session.execute(select(Cliente).where(Cliente.cpf == cpf))).scalar_one()
    assert (novo.telefone, novo.email) == ("(11) 98888-7777", "maria@teste.com")


# ── Limites ─────────────────────────────────────────────────────────────────

async def _sessao(db_session, redis):
    est = await criar_estabelecimento(db_session)
    servico = ChatService(db_session, redis)
    return servico, await servico.criar_sessao(estabelecimento_id=est.id)


async def test_mensagem_acima_do_limite_de_tamanho_e_recusada_sem_chamar_a_ia(db_session, monkeypatch):
    monkeypatch.setattr(settings, "chat_mensagem_max_caracteres", 50)
    servico, token = await _sessao(db_session, RedisFalso())

    with patch.object(ChatService, "_criar_llm", side_effect=AssertionError("nao deveria chamar a IA")):
        resultado = await servico.processar_mensagem(token, "a" * 51)

    assert resultado["limitado"] is True
    assert "longa" in resultado["resposta"]


async def test_sessao_acima_de_60_mensagens_por_hora_e_barrada(db_session, monkeypatch):
    monkeypatch.setattr(settings, "chat_mensagens_por_hora", 3)
    servico, token = await _sessao(db_session, RedisFalso())

    respostas = [await servico.processar_mensagem(token, "oi") for _ in range(4)]

    assert [bool(r.get("limitado")) for r in respostas] == [False, False, False, True]
    assert "muitas mensagens" in respostas[-1]["resposta"]


def test_limite_padrao_e_de_60_mensagens_por_hora():
    assert settings.chat_mensagens_por_hora == 60


async def test_emergencia_passa_mesmo_com_o_limite_de_mensagens_estourado(db_session, monkeypatch):
    monkeypatch.setattr(settings, "chat_mensagens_por_hora", 1)
    servico, token = await _sessao(db_session, RedisFalso())
    await servico.processar_mensagem(token, "oi")
    await servico.processar_mensagem(token, "oi")  # ja estourou

    resultado = await servico.processar_mensagem(token, "meu pai está com dor no peito")

    assert resultado["emergencia"] is True
    assert "192" in resultado["resposta"]


async def test_timeout_da_ia_devolve_resposta_graciosa_e_nao_derruba_a_sessao(db_session, monkeypatch):
    monkeypatch.setattr(settings, "chat_llm_timeout_segundos", 0.05)
    est, _, _, _ = await _unidade(db_session)
    redis = RedisFalso()
    servico = ChatService(db_session, redis)
    token = await servico.criar_sessao(estabelecimento_id=est.id)

    class ModeloLento:
        async def ainvoke(self, _mensagens):
            await asyncio.sleep(5)

    with patch.object(ChatService, "_criar_llm", return_value=ModeloLento()):
        for mensagem in ["oi", "Maria", "particular"]:
            resultado = await servico.processar_mensagem(token, mensagem)
        resultado = await servico.processar_mensagem(token, "Estou com dor de cabeça")

    assert resultado["fallback"] is True
    assert "demorando" in resultado["resposta"]
    # a sessao continua valida e a proxima tentativa funciona
    with patch.object(ChatService, "_criar_llm", return_value=ModeloFalso("Cardiologia")):
        resultado = await servico.processar_mensagem(token, "Estou com dor de cabeça")
    assert resultado.get("fallback") is not True


async def test_criacao_de_sessoes_por_ip_tem_limite(async_client, monkeypatch):
    monkeypatch.setattr(settings, "chat_sessoes_por_hora_por_ip", 2)
    redis = RedisFalso()

    with patch("app.api.v1.endpoints.chat.get_redis_client", return_value=redis):
        codigos = [
            (await async_client.post("/v1/chat/sessao", json={"estabelecimento_id": 999999})).status_code
            for _ in range(3)
        ]

    assert codigos[:2] != [429, 429] and 429 not in codigos[:2]
    assert codigos[2] == 429


def test_limite_padrao_de_sessoes_por_ip():
    assert settings.chat_sessoes_por_hora_por_ip == 20


# ── Lock por sessao ─────────────────────────────────────────────────────────

async def test_mensagens_simultaneas_da_mesma_sessao_sao_serializadas(db_session):
    redis = RedisFalso()
    servico, token = await _sessao(db_session, redis)
    ativos, pico = 0, 0
    original = ChatService._processar_mensagem

    async def instrumentado(self, *args, **kwargs):
        nonlocal ativos, pico
        ativos += 1
        pico = max(pico, ativos)
        await asyncio.sleep(0.05)
        try:
            return await original(self, *args, **kwargs)
        finally:
            ativos -= 1

    with patch.object(ChatService, "_processar_mensagem", instrumentado):
        await asyncio.gather(*[servico.processar_mensagem(token, "oi") for _ in range(3)])

    assert pico == 1
    assert f"chat:lock:{token}" not in redis.dados  # lock liberado


async def test_sessao_ocupada_alem_do_tempo_de_espera_responde_educadamente(db_session, monkeypatch):
    monkeypatch.setattr(settings, "chat_lock_espera_segundos", 0.2)
    redis = RedisFalso()
    servico, token = await _sessao(db_session, redis)
    redis.dados[f"chat:lock:{token}"] = "outro"  # outra mensagem ainda em processamento

    resultado = await servico.processar_mensagem(token, "oi")

    assert resultado["limitado"] is True
    assert "anterior" in resultado["resposta"]


async def test_lock_e_liberado_mesmo_quando_o_processamento_falha(db_session):
    redis = RedisFalso()
    servico, token = await _sessao(db_session, redis)

    with patch.object(ChatService, "_processar_mensagem", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            await servico.processar_mensagem(token, "oi")

    assert f"chat:lock:{token}" not in redis.dados


async def test_redis_fora_do_ar_nao_derruba_o_contador():
    class Quebrado:
        async def incr(self, _):
            raise ConnectionError("sem redis")

    assert await limites_chat.contar_na_janela(Quebrado(), "k") == 0


# ── _especialidade_id ───────────────────────────────────────────────────────

async def test_especialidade_prefere_igualdade_exata_e_nao_confunde_com_a_pediatrica(db_session):
    est = await criar_estabelecimento(db_session)
    geral = await criar_especialidade(db_session, est, nome="Cardiologia")
    await criar_especialidade(db_session, est, nome="Cardiologia Pediátrica")
    servico = ChatService(db_session, RedisFalso())

    assert await servico._especialidade_id(est.id, "Cardiologia") == geral.id
    assert await servico._especialidade_id(est.id, "cardiologia") == geral.id


async def test_especialidade_ignora_acento_e_aceita_parcial_unica_mas_nao_ambigua(db_session):
    est = await criar_estabelecimento(db_session)
    pediatrica = await criar_especialidade(db_session, est, nome="Cardiologia Pediátrica")
    await criar_especialidade(db_session, est, nome="Ortopedia Infantil")
    await criar_especialidade(db_session, est, nome="Ortopedia Esportiva")
    servico = ChatService(db_session, RedisFalso())

    assert await servico._especialidade_id(est.id, "cardiologia pediatrica") == pediatrica.id
    assert await servico._especialidade_id(est.id, "Pediátrica") == pediatrica.id  # parcial unica
    assert await servico._especialidade_id(est.id, "Ortopedia") is None  # ambigua: nao chuta
    assert await servico._especialidade_id(est.id, "100%") is None  # curinga do LIKE nao vale


# ── T168: link da sala e carteirinha de paciente cadastrado ─────────────────

async def test_teleconsulta_de_paciente_cadastrado_nao_devolve_o_link_no_chat(db_session):
    from unittest.mock import AsyncMock

    from app.models.teleconsulta import Teleconsulta
    from app.services.ia.chat_service import RESPOSTA_ONLINE
    from app.services.whatsapp.evolution import EvolutionProvider

    est, _, _, slot = await _unidade(db_session)
    slot.aceita_online = True
    await db_session.flush()
    vitima = await criar_cliente(db_session, est, nome="Beatriz Vitima", telefone="11911112222")

    with patch.object(EvolutionProvider, "enviar_mensagem", AsyncMock(return_value=True)) as whatsapp:
        _, respostas = await _conversar(
            db_session, RedisFalso(), est,
            ["oi", "Invasor", "particular", "Estou com dor de cabeça há três dias", f"confirmar:{slot.id}",
             RESPOSTA_ONLINE, vitima.cpf, "(11) 98888-7777", "invasor@x.com", "Sim"],
        )

    final = respostas[-1]
    atendimento = (await db_session.execute(select(Atendimento).where(Atendimento.slot_id == slot.id))).scalar_one()
    sala = (await db_session.execute(select(Teleconsulta).where(Teleconsulta.atendimento_id == atendimento.id))).scalar_one()
    assert final["teleconsulta_link"] is None
    assert sala.token_paciente not in final["resposta"]
    assert "contato do seu cadastro" in final["resposta"]
    # o link vai só ao telefone registrado
    assert whatsapp.await_args.args[0].endswith("11911112222")
    assert sala.token_paciente in whatsapp.await_args.args[1]


async def test_teleconsulta_de_paciente_novo_continua_devolvendo_o_link(db_session):
    from unittest.mock import AsyncMock

    from app.services.ia.chat_service import RESPOSTA_ONLINE
    from app.services.whatsapp.evolution import EvolutionProvider

    est, _, _, slot = await _unidade(db_session)
    slot.aceita_online = True
    await db_session.flush()

    with patch.object(EvolutionProvider, "enviar_mensagem", AsyncMock(return_value=True)):
        _, respostas = await _conversar(
            db_session, RedisFalso(), est,
            ["oi", "Maria", "particular", "Estou com dor de cabeça há três dias", f"confirmar:{slot.id}",
             RESPOSTA_ONLINE, cpf_valido(), "(11) 98888-7777", "maria@x.com", "Sim"],
        )

    assert respostas[-1]["teleconsulta_link"]


async def _agendar_com_convenio(db_session, est, slot, cpf, numero):
    return await _conversar(
        db_session, RedisFalso(), est,
        ["oi", "Invasor", "Unimed", "Estou com dor de cabeça há três dias", f"confirmar:{slot.id}",
         cpf, numero, "(11) 98888-7777", "invasor@x.com", "Sim"],
    )


async def test_visitante_nao_cria_carteirinha_em_paciente_cadastrado(db_session):
    from app.models.cliente_convenio import ClienteConvenio
    from tests.fabrica import criar_convenio

    est, _, _, slot = await _unidade(db_session)
    convenio = await criar_convenio(db_session, est, nome="Unimed")
    vitima = await criar_cliente(db_session, est, nome="Beatriz Vitima")

    _, respostas = await _agendar_com_convenio(db_session, est, slot, vitima.cpf, "99999999")

    assert "PROTO-" in respostas[-1]["resposta"]
    carteirinhas = (
        await db_session.execute(select(ClienteConvenio).where(ClienteConvenio.cliente_id == vitima.id))
    ).scalars().all()
    assert carteirinhas == []
    atendimento = (await db_session.execute(select(Atendimento).where(Atendimento.slot_id == slot.id))).scalar_one()
    assert atendimento.cliente_convenio_id is None
    assert convenio.id  # convenio da unidade existe


async def test_visitante_com_carteirinha_ja_cadastrada_reaproveita_sem_alterar(db_session):
    from app.models.cliente_convenio import ClienteConvenio
    from tests.fabrica import criar_convenio

    est, _, _, slot = await _unidade(db_session)
    convenio = await criar_convenio(db_session, est, nome="Unimed")
    vitima = await criar_cliente(db_session, est, nome="Beatriz Vitima")
    existente = ClienteConvenio(
        cliente_id=vitima.id, convenio_id=convenio.id, numero_carteirinha="12345678", principal=True
    )
    db_session.add(existente)
    await db_session.flush()

    await _agendar_com_convenio(db_session, est, slot, vitima.cpf, "12345678")

    atendimento = (await db_session.execute(select(Atendimento).where(Atendimento.slot_id == slot.id))).scalar_one()
    assert atendimento.cliente_convenio_id == existente.id
    total = (await db_session.execute(select(ClienteConvenio).where(ClienteConvenio.cliente_id == vitima.id))).scalars().all()
    assert len(total) == 1


async def test_paciente_novo_com_convenio_ganha_a_carteirinha(db_session):
    from app.models.cliente_convenio import ClienteConvenio
    from tests.fabrica import criar_convenio

    est, _, _, slot = await _unidade(db_session)
    await criar_convenio(db_session, est, nome="Unimed")
    cpf = cpf_valido()

    await _agendar_com_convenio(db_session, est, slot, cpf, "12345678")

    novo = (await db_session.execute(select(Cliente).where(Cliente.cpf == cpf))).scalar_one()
    carteirinhas = (await db_session.execute(select(ClienteConvenio).where(ClienteConvenio.cliente_id == novo.id))).scalars().all()
    assert [c.numero_carteirinha for c in carteirinhas] == ["12345678"]
