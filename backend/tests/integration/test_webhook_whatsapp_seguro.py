"""T169 — webhook do WhatsApp autenticado, por unidade, sem reprocessar a mesma mensagem."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.licenca import Licenca, LicencaStatus
from app.models.sessao_chat import SessaoChat
from app.models.token_usage import TokenUsage
from app.services import mensageria
from app.services.ia.chat_service import ChatService
from app.services.whatsapp.evolution import EvolutionProvider
from tests.fabrica import (
    RedisFalso,
    criar_cliente,
    criar_especialidade,
    criar_estabelecimento,
    criar_profissional,
    criar_slot,
)

URL = "/v1/chat/webhook/whatsapp"
TOKEN = "segredo-do-webhook-de-teste"
CABECALHO = {"X-Webhook-Token": TOKEN}


@pytest.fixture(autouse=True)
def _token_configurado(monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_webhook_token", TOKEN, raising=False)


def _payload(instancia="clinica-a", jid="5511977776666@s.whatsapp.net", texto="oi", msg_id="m1"):
    return {
        "event": "messages.upsert",
        "instance": instancia,
        "data": {
            "key": {"remoteJid": jid, "fromMe": False, "id": msg_id},
            "message": {"conversation": texto},
        },
    }


class ModeloFalso:
    async def ainvoke(self, _mensagens):
        return SimpleNamespace(
            content="Entendi. Recomendo uma consulta com Cardiologia.",
            response_metadata={"token_usage": {"prompt_tokens": 200, "completion_tokens": 30}},
        )


async def _unidade(db, instancia="clinica-a", plano="pro"):
    est = await criar_estabelecimento(db, whatsapp_instance=instancia)
    if plano != "pro":
        lic = (await db.execute(select(Licenca).where(Licenca.estabelecimento_id == est.id))).scalar_one()
        lic.plano = plano
        await db.flush()
    return est


async def _postar(client, redis, payload, cabecalho=CABECALHO, envio=None):
    envio = envio or AsyncMock(return_value=True)
    with (
        patch("app.api.v1.endpoints.chat.get_redis_client", return_value=redis),
        patch.object(EvolutionProvider, "enviar_mensagem", envio),
        patch.object(ChatService, "_criar_llm", return_value=ModeloFalso()),
    ):
        return await client.post(URL, json=payload, headers=cabecalho), envio


async def test_sem_token_ou_token_falso_recebe_401_e_nada_e_processado(db_session, async_client):
    await _unidade(db_session)
    redis = RedisFalso()
    for cabecalho in ({}, {"X-Webhook-Token": "errado"}):
        resposta, envio = await _postar(async_client, redis, _payload(), cabecalho)
        assert resposta.status_code == 401
        envio.assert_not_awaited()
    assert redis.dados == {}


async def test_sem_segredo_configurado_rejeita_tudo_fora_do_debug(db_session, async_client, monkeypatch):
    await _unidade(db_session)
    monkeypatch.setattr(settings, "whatsapp_webhook_token", "")
    monkeypatch.setattr(settings, "debug", False)
    resposta, _ = await _postar(async_client, RedisFalso(), _payload(), {})
    assert resposta.status_code == 401
    resposta, _ = await _postar(async_client, RedisFalso(), _payload(), {"X-Webhook-Token": ""})
    assert resposta.status_code == 401


async def test_instancia_desconhecida_e_ignorada_com_200(db_session, async_client):
    await _unidade(db_session)
    redis = RedisFalso()
    resposta, envio = await _postar(async_client, redis, _payload(instancia="de-outra-pessoa"))
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "ignorado"}
    envio.assert_not_awaited()


async def test_sessao_nasce_na_unidade_da_instancia_com_billing(db_session, async_client):
    est = await _unidade(db_session)
    esp = await criar_especialidade(db_session, est)
    await criar_slot(db_session, est, await criar_profissional(db_session, est, esp))
    redis = RedisFalso()
    for i, texto in enumerate(["oi", "Maria Souza", "particular", "Estou com dor de cabeça há três dias"]):
        resposta, envio = await _postar(async_client, redis, _payload(texto=texto, msg_id=f"m{i}"))
        assert resposta.status_code == 200
        envio.assert_awaited_once()

    chaves = [k for k in redis.dados if k.startswith("chat:session:")]
    assert len(chaves) == 1
    dados = json.loads(redis.dados[chaves[0]])
    assert dados["estabelecimento_id"] == est.id
    assert dados["canal"] == "WHATSAPP"
    assert dados["sessao_id"] is not None
    sessao = (await db_session.execute(select(SessaoChat).where(SessaoChat.id == dados["sessao_id"]))).scalar_one()
    assert sessao.estabelecimento_id == est.id
    usos = (await db_session.execute(select(TokenUsage).where(TokenUsage.session_id == sessao.id))).scalars().all()
    assert usos and usos[0].estabelecimento_id == est.id


async def test_mensagem_repetida_e_processada_uma_vez(db_session, async_client):
    await _unidade(db_session)
    redis = RedisFalso()
    primeira, envio = await _postar(async_client, redis, _payload(msg_id="igual"))
    segunda, envio2 = await _postar(async_client, redis, _payload(msg_id="igual"))
    assert primeira.json() == {"status": "processado"}
    assert segunda.json() == {"status": "duplicado"}
    envio.assert_awaited_once()
    envio2.assert_not_awaited()
    assert [t for k, t in redis.ttl.items() if k.startswith("wa:msg:")] == [86400]


async def test_plano_sem_whatsapp_e_recusado(db_session, async_client):
    await _unidade(db_session, plano="basico")
    redis = RedisFalso()
    resposta, envio = await _postar(async_client, redis, _payload())
    assert resposta.status_code == 200
    assert resposta.json() == {"status": "recusado"}
    envio.assert_not_awaited()
    assert not [k for k in redis.dados if k.startswith("chat:session:")]


async def test_licenca_suspensa_e_recusada(db_session, async_client):
    est = await _unidade(db_session)
    lic = (await db_session.execute(select(Licenca).where(Licenca.estabelecimento_id == est.id))).scalar_one()
    lic.status = LicencaStatus.SUSPENSA
    await db_session.flush()
    resposta, envio = await _postar(async_client, RedisFalso(), _payload())
    assert resposta.json() == {"status": "recusado"}
    envio.assert_not_awaited()


async def test_oferta_de_outra_unidade_nao_e_respondida_pela_instancia_errada(db_session, async_client):
    a = await _unidade(db_session, instancia="clinica-a")
    await _unidade(db_session, instancia="clinica-b")
    cliente = await criar_cliente(db_session, a, telefone="11922221111")
    redis = RedisFalso()
    await mensageria.registrar_pendencia(
        redis, cliente.telefone,
        {"tipo": "fila", "fila_id": 999999, "estabelecimento_id": a.id}, ttl=600,
    )
    pendente = AsyncMock()
    with patch("app.services.whatsapp_respostas.responder_oferta_fila", pendente):
        resposta, _ = await _postar(
            async_client, redis, _payload(instancia="clinica-b", jid="5511922221111@s.whatsapp.net", texto="1")
        )
    assert resposta.status_code == 200
    pendente.assert_not_awaited()
    assert await mensageria.obter_pendencia(redis, cliente.telefone) is not None


async def test_pendencia_sem_unidade_registrada_nao_e_honrada(db_session):
    from app.services.whatsapp_respostas import tratar_resposta_pendente

    redis = RedisFalso()
    await mensageria.registrar_pendencia(redis, "11922221111", {"tipo": "fila", "fila_id": 1}, ttl=60)
    assert await tratar_resposta_pendente(db_session, redis, "11922221111", "1", estabelecimento_id=1) is None


def test_provedor_desconhecido_falha_alto():
    from app.services.whatsapp.factory import get_whatsapp_provider

    with patch("app.services.whatsapp.factory.settings") as cfg:
        cfg.whatsapp_provider = "provedor_inexistente"
        with pytest.raises(ValueError):
            get_whatsapp_provider()


# ── Fix round 1: envios iniciados pelo sistema usam a instância da unidade ───

async def test_instancia_da_unidade_cai_na_global_so_quando_nao_configurada(db_session, monkeypatch):
    from app.services.mensageria import instancia_da_unidade

    com = await _unidade(db_session, instancia="inst-com")
    sem = await criar_estabelecimento(db_session)
    monkeypatch.setattr(settings, "whatsapp_instance", "global")
    assert await instancia_da_unidade(db_session, com.id) == "inst-com"
    assert await instancia_da_unidade(db_session, sem.id) == "global"


async def test_oferta_da_fila_da_unidade_b_sai_pela_instancia_de_b_e_a_resposta_e_aceita(db_session, async_client):
    from app.services.fila_espera_service import FilaEsperaService, processar_fila
    from tests.fabrica import nas_unidades_do_teste

    await _unidade(db_session, instancia="clinica-a")
    b = await _unidade(db_session, instancia="clinica-b")
    esp = await criar_especialidade(db_session, b)
    prof = await criar_profissional(db_session, b, esp)
    slot = await criar_slot(db_session, b, prof)
    cliente = await criar_cliente(db_session, b, telefone="11922221111")
    await FilaEsperaService(db_session).entrar_sem_duplicar(cliente.id, b.id, esp.id, None)
    redis, envio = RedisFalso(), AsyncMock(return_value=True)

    with patch.object(EvolutionProvider, "enviar_mensagem", envio):
        await nas_unidades_do_teste(processar_fila, db_session, redis)
    assert envio.await_args.kwargs["instancia"] == "clinica-b"

    resposta, envio2 = await _postar(
        async_client, redis, _payload(instancia="clinica-b", jid="5511922221111@s.whatsapp.net", texto="1")
    )
    assert resposta.json() == {"status": "processado"}
    assert "Agendamento confirmado" in envio2.await_args.args[1]
    assert envio2.await_args.kwargs["instancia"] == "clinica-b"
    assert slot.status.value == "AGENDADO"


async def test_remarcacao_sai_pela_instancia_da_unidade(db_session):
    from app.models.atendimento import MotivoCancelamento
    from app.services.reagendamento_service import cancelar_com_motivo
    from tests.fabrica import criar_atendimento

    est = await _unidade(db_session, instancia="clinica-b")
    esp = await criar_especialidade(db_session, est)
    prof = await criar_profissional(db_session, est, esp)
    slot = await criar_slot(db_session, est, prof)
    cliente = await criar_cliente(db_session, est, telefone="11955554444")
    atendimento = await criar_atendimento(db_session, slot, cliente, prof)
    await criar_slot(db_session, est, prof, dias=4)
    envio = AsyncMock(return_value=True)
    with patch.object(EvolutionProvider, "enviar_mensagem", envio):
        await cancelar_com_motivo(
            db_session, RedisFalso(), atendimento_id=atendimento.id, texto_motivo="Agenda fechada",
            origem=MotivoCancelamento.ESTABELECIMENTO, estabelecimento_id=est.id, avisar=AsyncMock(),
        )
    assert envio.await_args.kwargs["instancia"] == "clinica-b"


async def test_lembrete_recebe_a_instancia_da_unidade():
    from unittest.mock import MagicMock

    from app.workers.lembretes import enviar_lembrete

    consulta = MagicMock()
    with (
        patch("app.workers.lembretes.enviar_mensagem_whatsapp", new_callable=AsyncMock) as wa,
        patch("app.workers.lembretes.enviar_email", new_callable=AsyncMock),
    ):
        await enviar_lembrete(consulta, tipo="D-1", instancia="clinica-b")
    assert wa.await_args.kwargs["instancia"] == "clinica-b"


async def test_codigo_de_login_sai_pela_instancia_da_unidade():
    from app.services import auth_service

    envio = AsyncMock(return_value=True)
    with patch.object(auth_service.mensageria, "enviar_whatsapp", envio):
        await auth_service._enviar_codigo("11999990000", "codigo", instancia="clinica-b")
    assert envio.await_args.kwargs["instancia"] == "clinica-b"


# ── Pendência por telefone E unidade ─────────────────────────────────────────

async def test_ofertas_de_duas_unidades_para_o_mesmo_numero_convivem():
    redis = RedisFalso()
    await mensageria.registrar_pendencia(redis, "11922221111", {"tipo": "fila", "fila_id": 1}, ttl=60, estabelecimento_id=1)
    await mensageria.registrar_pendencia(redis, "11922221111", {"tipo": "fila", "fila_id": 2}, ttl=60, estabelecimento_id=2)
    assert (await mensageria.obter_pendencia(redis, "11922221111", estabelecimento_id=1))["fila_id"] == 1
    assert (await mensageria.obter_pendencia(redis, "11922221111", estabelecimento_id=2))["fila_id"] == 2
    await mensageria.limpar_pendencia(redis, "11922221111", estabelecimento_id=1)
    assert await mensageria.obter_pendencia(redis, "11922221111", estabelecimento_id=1) is None
    assert await mensageria.obter_pendencia(redis, "11922221111", estabelecimento_id=2) is not None


# ── Dedup: só libera a chave se a resposta ainda não saiu ────────────────────

async def test_erro_depois_da_resposta_enviada_mantem_a_chave_de_dedup(db_session, async_client):
    await _unidade(db_session)
    redis = RedisFalso()
    with patch("app.api.v1.endpoints.chat.mascarar_telefone", side_effect=RuntimeError("falha pos-envio")):
        with pytest.raises(RuntimeError):
            await _postar(async_client, redis, _payload(msg_id="pos-envio"))
    assert any(k.startswith("wa:msg:") for k in redis.dados)


async def test_erro_antes_da_resposta_libera_a_chave_de_dedup(db_session, async_client):
    await _unidade(db_session)
    redis = RedisFalso()
    with patch.object(ChatService, "processar_mensagem", AsyncMock(side_effect=RuntimeError("antes"))):
        with pytest.raises(RuntimeError):
            await _postar(async_client, redis, _payload(msg_id="pre-envio"))
    assert not any(k.startswith("wa:msg:") for k in redis.dados)


# ── Endpoint ADMIN_GLOBAL da instância ───────────────────────────────────────

async def test_admin_global_define_e_limpa_a_instancia_da_unidade(db_session, async_client):
    est = await criar_estabelecimento(db_session)
    from tests.fabrica import cabecalho

    url = f"/v1/admin/estabelecimentos/{est.id}/whatsapp-instance"
    ok = await async_client.put(url, json={"instancia": "nova-inst"}, headers=cabecalho(est, role="ADMIN_GLOBAL"))
    assert ok.status_code == 200 and ok.json()["whatsapp_instance"] == "nova-inst"
    limpa = await async_client.put(url, json={"instancia": None}, headers=cabecalho(est, role="ADMIN_GLOBAL"))
    assert limpa.status_code == 200 and limpa.json()["whatsapp_instance"] is None


async def test_instancia_ja_usada_por_outra_unidade_da_409(db_session, async_client):
    from tests.fabrica import cabecalho

    a = await _unidade(db_session, instancia="ocupada")
    b = await criar_estabelecimento(db_session)
    r = await async_client.put(
        f"/v1/admin/estabelecimentos/{b.id}/whatsapp-instance", json={"instancia": "ocupada"},
        headers=cabecalho(b, role="ADMIN_GLOBAL"),
    )
    assert r.status_code == 409
    assert a.id != b.id


async def test_admin_de_unidade_nao_define_instancia(db_session, async_client):
    from tests.fabrica import cabecalho

    est = await criar_estabelecimento(db_session)
    r = await async_client.put(
        f"/v1/admin/estabelecimentos/{est.id}/whatsapp-instance", json={"instancia": "x"}, headers=cabecalho(est),
    )
    assert r.status_code == 403
