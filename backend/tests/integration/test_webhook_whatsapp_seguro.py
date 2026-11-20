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
