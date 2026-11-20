"""T170 — jobs agendados e limites: lembretes idempotentes no fuso da unidade, workers sem
`get_event_loop`, quotas do plano, limites de billing persistidos e fronteira de dia em UTC."""

import importlib
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core.tempo import periodo_utc
from app.models.atendimento import AtendimentoCanal, AtendimentoStatus
from app.models.avaliacao import Avaliacao, AvaliacaoCanal
from app.models.fila_espera import FilaEspera
from app.models.licenca import Licenca
from app.schemas.atendimento import AtendimentoCreate
from app.services import avaliacao_service, relatorio_service
from app.services.agenda_service import AgendaService
from app.services.licenca_service import QuotaConsultasExcedidaError
from app.workers import lembretes
from tests.fabrica import (
    cabecalho,
    criar_atendimento,
    criar_cliente,
    criar_especialidade,
    criar_estabelecimento,
    criar_profissional,
    criar_slot,
    nas_unidades_do_teste,
)

UTC = timezone.utc


async def _cenario(db, data, hora, status=AtendimentoStatus.AGENDADA, **campos_unidade):
    est = await criar_estabelecimento(db, **campos_unidade)
    esp = await criar_especialidade(db, est)
    prof = await criar_profissional(db, est, esp)
    cliente = await criar_cliente(db, est)
    slot = await criar_slot(db, est, prof, data=data, hora=hora)
    return est, esp, prof, cliente, slot, await criar_atendimento(db, slot, cliente, prof, status=status)


async def _plano(db, est, plano):
    licenca = (await db.execute(select(Licenca).where(Licenca.estabelecimento_id == est.id))).scalar_one()
    licenca.plano = plano
    await db.flush()


class Envios:
    def __init__(self, resultado=True):
        self.ids = []
        self.resultado = resultado

    async def __call__(self, atendimento, tipo="D-1", instancia=None):
        self.ids.append(atendimento.id)
        return self.resultado


# ---------- periodo em UTC ----------


def test_periodo_utc_cobre_o_dia_local_inteiro():
    inicio, fim = periodo_utc(date(2026, 5, 9), date(2026, 5, 9), "America/Sao_Paulo")

    assert inicio == datetime(2026, 5, 9, 3, 0, tzinfo=UTC)
    assert fim == datetime(2026, 5, 10, 3, 0, tzinfo=UTC)  # exclusivo


# ---------- fronteira de dia: 23:30 local ----------


async def test_avaliacao_das_2330_locais_cai_no_dia_local_e_nao_no_dia_utc(db_session):
    est, esp, prof, cliente, slot, atend = await _cenario(db_session, date(2026, 5, 9), time(10, 0))
    # 23:30 de 09/05 em Brasília = 02:30 de 10/05 em UTC
    db_session.add(
        Avaliacao(
            atendimento_id=atend.id, cliente_id=cliente.id, profissional_id=prof.id,
            estabelecimento_id=est.id, nota=5, canal=AvaliacaoCanal.WHATSAPP,
            created_at=datetime(2026, 5, 10, 2, 30, tzinfo=UTC),
        )
    )
    await db_session.flush()

    no_dia_local = await avaliacao_service.resumo_nps(db_session, est.id, date(2026, 5, 9), date(2026, 5, 9))
    no_dia_utc = await avaliacao_service.resumo_nps(db_session, est.id, date(2026, 5, 10), date(2026, 5, 10))
    lista = await avaliacao_service.listar_avaliacoes(db_session, est.id, date(2026, 5, 9), date(2026, 5, 9))

    assert no_dia_local["geral"]["total"] == 1
    assert no_dia_utc["geral"]["total"] == 0
    assert len(lista) == 1


async def test_fila_e_agendamentos_das_2330_locais_entram_no_relatorio_do_dia_local(db_session):
    est, esp, prof, cliente, slot, atend = await _cenario(db_session, date(2026, 5, 9), time(10, 0))
    atend.canal_origem = AtendimentoCanal.WHATSAPP
    atend.created_at = datetime(2026, 5, 10, 2, 30, tzinfo=UTC)
    db_session.add(
        FilaEspera(
            cliente_id=cliente.id, especialidade_id=esp.id, estabelecimento_id=est.id,
            created_at=datetime(2026, 5, 10, 2, 30, tzinfo=UTC),
        )
    )
    await db_session.flush()

    custo = await relatorio_service.custo_por_agendamento(db_session, est.id, date(2026, 5, 9), date(2026, 5, 9))
    custo_utc = await relatorio_service.custo_por_agendamento(db_session, est.id, date(2026, 5, 10), date(2026, 5, 10))
    fila = await relatorio_service.fila_espera(db_session, est.id, date(2026, 5, 9), date(2026, 5, 9))

    assert custo["agendamentos_chat"] == 1
    assert custo_utc["agendamentos_chat"] == 0
    assert fila["entradas"] == 1


# ---------- lembretes ----------


async def test_d1_usa_o_fuso_da_unidade(db_session):
    # 02:00 UTC de 10/06 = 23:00 de 09/06 em Brasília (amanhã local = 10/06); 14:00 de 10/06 em Auckland
    agora = datetime(2026, 6, 10, 2, 0, tzinfo=UTC)
    _, _, _, _, _, brasilia = await _cenario(db_session, date(2026, 6, 10), time(9, 0))
    _, _, _, _, _, auckland = await _cenario(
        db_session, date(2026, 6, 10), time(9, 0), timezone="Pacific/Auckland"
    )
    envios = Envios()

    await nas_unidades_do_teste(lembretes.processar_lembretes, db_session, "D-1", agora_utc=agora, enviar=envios)

    assert envios.ids == [brasilia.id]


async def test_d1_e_idempotente_e_alcanca_confirmadas(db_session):
    agora = datetime(2026, 6, 9, 15, 0, tzinfo=UTC)  # 12:00 em Brasília
    _, _, _, _, _, agendada = await _cenario(db_session, date(2026, 6, 10), time(9, 0))
    _, _, _, _, _, confirmada = await _cenario(
        db_session, date(2026, 6, 10), time(9, 0), status=AtendimentoStatus.CONFIRMADA
    )
    _, _, _, _, _, cancelada = await _cenario(
        db_session, date(2026, 6, 10), time(9, 0), status=AtendimentoStatus.CANCELADA
    )
    envios = Envios()

    primeira = await nas_unidades_do_teste(lembretes.processar_lembretes, db_session, "D-1", agora_utc=agora, enviar=envios)
    segunda = await nas_unidades_do_teste(
        lembretes.processar_lembretes, db_session, "D-1", agora_utc=agora + timedelta(hours=1), enviar=envios
    )

    assert sorted(envios.ids) == sorted([agendada.id, confirmada.id])
    assert (primeira, segunda) == ({"enviados": 2}, {"enviados": 0})
    assert agendada.lembrete_d1_enviado_em is not None
    assert cancelada.lembrete_d1_enviado_em is None


async def test_h2_envia_so_na_janela_local_e_uma_unica_vez(db_session):
    agora = datetime(2026, 6, 10, 15, 0, tzinfo=UTC)  # 12:00 em Brasília
    est, esp, prof, cliente, slot, dentro = await _cenario(db_session, date(2026, 6, 10), time(13, 30))
    fora = await criar_atendimento(
        db_session, await criar_slot(db_session, est, prof, data=date(2026, 6, 10), hora=time(16, 0)),
        await criar_cliente(db_session, est), prof,
    )
    passado = await criar_atendimento(
        db_session, await criar_slot(db_session, est, prof, data=date(2026, 6, 10), hora=time(11, 0)),
        await criar_cliente(db_session, est), prof,
    )
    envios = Envios()

    for minutos in (0, 30, 60):
        await lembretes.processar_lembretes(
            db_session, "H-2", agora_utc=agora + timedelta(minutes=minutos), enviar=envios, estabelecimento_id=est.id
        )

    assert envios.ids == [dentro.id]
    assert fora.lembrete_h2_enviado_em is None and passado.lembrete_h2_enviado_em is None


async def test_h2_atravessa_a_meia_noite_local(db_session):
    agora = datetime(2026, 6, 10, 2, 0, tzinfo=UTC)  # 23:00 de 09/06 em Brasília
    est, _, _, _, _, atend = await _cenario(db_session, date(2026, 6, 10), time(0, 30))
    envios = Envios()

    await lembretes.processar_lembretes(db_session, "H-2", agora_utc=agora, enviar=envios, estabelecimento_id=est.id)

    assert envios.ids == [atend.id]


async def test_lembrete_que_falha_nos_dois_canais_pode_ser_tentado_de_novo(db_session):
    agora = datetime(2026, 6, 9, 15, 0, tzinfo=UTC)
    est, _, _, _, _, atend = await _cenario(db_session, date(2026, 6, 10), time(9, 0))

    await lembretes.processar_lembretes(
        db_session, "D-1", agora_utc=agora, enviar=Envios(resultado=False), estabelecimento_id=est.id
    )
    assert atend.lembrete_d1_enviado_em is None

    ok = Envios()
    await lembretes.processar_lembretes(db_session, "D-1", agora_utc=agora, enviar=ok, estabelecimento_id=est.id)
    assert ok.ids == [atend.id]


@pytest.mark.parametrize(
    ("modulo", "tarefa"),
    [
        ("app.workers.lembretes", "enviar_lembretes_d1"),
        ("app.workers.lembretes", "enviar_lembretes_h2"),
        ("app.workers.billing_alert", "verificar_billing_diario"),
    ],
)
def test_tasks_rodam_pelo_executar_e_nao_pelo_get_event_loop(modulo, tarefa):
    mod = importlib.import_module(modulo)
    with patch(f"{modulo}.executar", return_value={"ok": True}) as executar:
        resultado = getattr(mod, tarefa)()

    executar.assert_called_once()
    assert resultado == {"ok": True}


# ---------- quotas do plano ----------


async def test_criar_profissional_respeita_a_quota_do_plano(db_session, async_client):
    est = await criar_estabelecimento(db_session)
    esp = await criar_especialidade(db_session, est)
    await criar_profissional(db_session, est, esp)
    await _plano(db_session, est, "basico")  # 1 médico

    resposta = await async_client.post(
        "/v1/profissionais/",
        json={"nome": "Dr. Novo", "registro_profissional": "CRM-99999", "especialidade_id": esp.id,
              "telefone": "11999990000", "email": "novo@teste.com"},
        headers=cabecalho(est),
    )

    assert resposta.status_code == 402
    assert "Quota de médicos" in resposta.json()["detail"]


async def test_agendar_respeita_a_quota_mensal_em_qualquer_canal(db_session, async_client, monkeypatch):
    from app.core.config import PLANO_QUOTAS

    monkeypatch.setitem(PLANO_QUOTAS, "basico", {**PLANO_QUOTAS["basico"], "max_consultas_mes": 1})
    est = await criar_estabelecimento(db_session)
    esp = await criar_especialidade(db_session, est)
    prof = await criar_profissional(db_session, est, esp)
    cliente = await criar_cliente(db_session, est)
    primeiro = await criar_slot(db_session, est, prof)
    segundo = await criar_slot(db_session, est, prof)
    await _plano(db_session, est, "basico")
    servico = AgendaService(db_session)

    def pedido(slot):
        return AtendimentoCreate(slot_id=slot.id, cliente_id=cliente.id, profissional_id=prof.id, especialidade_id=esp.id)

    await servico.agendar_consulta(pedido(primeiro), est.id)
    with pytest.raises(QuotaConsultasExcedidaError):
        await servico.agendar_consulta(pedido(segundo), est.id)

    resposta = await async_client.post(
        "/v1/agenda/atendimentos", json=pedido(segundo).model_dump(mode="json"), headers=cabecalho(est)
    )
    assert resposta.status_code == 402


# ---------- limites de billing ----------


async def test_so_admin_global_altera_os_limites_de_billing(db_session, async_client):
    est = await criar_estabelecimento(db_session)

    gestor = await async_client.patch("/v1/billing/config", json={"daily_limit_usd": 99}, headers=cabecalho(est))
    leitura = await async_client.get("/v1/billing/config", headers=cabecalho(est))

    assert gestor.status_code == 403
    assert leitura.status_code == 200
    assert leitura.json()["daily_limit_usd"] != 99


async def test_limites_de_billing_sao_persistidos_e_lidos_pelo_worker(db_session, async_client):
    from app.core.config import settings
    from app.workers import billing_alert

    est = await criar_estabelecimento(db_session)
    antes = settings.daily_limit_usd

    resposta = await async_client.patch(
        "/v1/billing/config",
        json={"daily_limit_usd": 5, "alert_threshold": 0.5},
        headers=cabecalho(est, role="ADMIN_GLOBAL"),
    )
    leitura = await async_client.get("/v1/billing/config", headers=cabecalho(est))

    assert resposta.status_code == 200
    assert leitura.json()["daily_limit_usd"] == 5
    assert leitura.json()["alert_threshold"] == 0.5
    assert settings.daily_limit_usd == antes  # a configuração em memória não é mais alterada

    with patch("app.services.ia.billing.obter_custo_diario_total", AsyncMock(return_value=Decimal("2.6"))):
        resultado = await billing_alert.avaliar_custo_diario(db_session)
    assert resultado["nivel"] == "warning"  # 52% de $5 com alerta em 50%
    assert "desativar_premium" not in resultado
