"""T166 — reserva atômica de horário: dois pedidos nunca ficam com o mesmo slot.

Cenários com banco real. O de concorrência usa duas sessões independentes e confirma (commit) os dados,
por isso limpa tudo no fim; os demais rodam na transação com rollback.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.atendimento import Atendimento, AtendimentoCanal, AtendimentoStatus, AtendimentoTipo
from app.models.cliente import Cliente
from app.models.fila_espera import FilaEspera, FilaEsperaStatus
from app.models.profissional_estabelecimento import ProfissionalEstabelecimento
from app.models.reagendamento import ReagendamentoOferta, ReagendamentoStatus
from app.models.slot import Slot, SlotStatus
from app.schemas.atendimento import AtendimentoCreate
from app.services.agenda_service import AgendaService, SlotIndisponivelError, SlotNaoEncontradoError
from app.services.fila_espera_service import processar_fila, responder_oferta_fila
from app.services.reagendamento_service import responder_reagendamento
from app.services.slot_reserva import tomar_slot
from app.workers.celery_app import celery_app
from app.workers.slot_cleanup import _limpar_slots_reservados
from tests.fabrica import (
    Caixa,
    RedisFalso,
    cabecalho,
    criar_atendimento,
    criar_cliente,
    criar_especialidade,
    criar_estabelecimento,
    criar_profissional,
    criar_slot,
    nas_unidades_do_teste,
)


async def _cenario(db):
    est = await criar_estabelecimento(db)
    esp = await criar_especialidade(db, est)
    prof = await criar_profissional(db, est, esp)
    cliente = await criar_cliente(db, est)
    slot = await criar_slot(db, est, prof)
    return est, esp, prof, cliente, slot


def _pedido(slot, cliente, prof, esp) -> AtendimentoCreate:
    return AtendimentoCreate(
        slot_id=slot.id, cliente_id=cliente.id, profissional_id=prof.id, especialidade_id=esp.id
    )


async def _total_atendimentos(db, slot_id: int) -> int:
    return (
        await db.execute(select(func.count()).select_from(Atendimento).where(Atendimento.slot_id == slot_id))
    ).scalar_one()


async def _ocupar_so_no_banco(db, slot_id: int) -> None:
    """Outra sessão agendou o slot: o banco diz AGENDADO mas o objeto em memória continua DISPONIVEL."""
    await db.execute(
        update(Slot).where(Slot.id == slot_id).values(status=SlotStatus.AGENDADO)
        .execution_options(synchronize_session=False)
    )


# ---------------------------------------------------------------- tomada atômica


async def test_tomar_slot_so_funciona_uma_vez(db_session):
    est, _, _, _, slot = await _cenario(db_session)

    assert await tomar_slot(db_session, slot.id, estabelecimento_id=est.id) is True
    assert await tomar_slot(db_session, slot.id, estabelecimento_id=est.id) is False
    await db_session.refresh(slot)
    assert slot.status == SlotStatus.AGENDADO


async def test_tomar_slot_de_outra_unidade_nao_pega(db_session):
    _, _, _, _, slot = await _cenario(db_session)
    outra = await criar_estabelecimento(db_session)

    assert await tomar_slot(db_session, slot.id, estabelecimento_id=outra.id) is False


async def test_dois_pedidos_simultaneos_pelo_mesmo_slot_so_um_agenda(db_engine):
    """Duas sessões independentes, em paralelo: uma agenda, a outra recebe SlotIndisponivelError."""
    fabrica = async_sessionmaker(bind=db_engine, expire_on_commit=False)
    async with fabrica() as setup:
        est, esp, prof, cliente_a, slot = await _cenario(setup)
        cliente_b = await criar_cliente(setup, est, nome="Joao Souza")
        await setup.commit()
        ids = dict(est=est.id, prof=prof.id, esp=esp.id, slot=slot.id, a=cliente_a.id, b=cliente_b.id)

    async def agendar(cliente_id: int):
        async with fabrica() as sessao:
            try:
                dados = AtendimentoCreate(
                    slot_id=ids["slot"], cliente_id=cliente_id,
                    profissional_id=ids["prof"], especialidade_id=ids["esp"],
                )
                await AgendaService(sessao).agendar_consulta(dados, ids["est"])
                await sessao.commit()
                return "ok"
            except SlotIndisponivelError:
                await sessao.rollback()
                return "ocupado"

    try:
        resultados = await asyncio.gather(agendar(ids["a"]), agendar(ids["b"]))
        assert sorted(resultados) == ["ocupado", "ok"]
        async with fabrica() as leitura:
            total = await _total_atendimentos(leitura, ids["slot"])
            status = (await leitura.execute(select(Slot.status).where(Slot.id == ids["slot"]))).scalar_one()
        assert total == 1 and status == SlotStatus.AGENDADO
    finally:
        async with fabrica() as limpeza:
            await limpeza.execute(delete(Atendimento).where(Atendimento.estabelecimento_id == ids["est"]))
            await limpeza.execute(delete(Slot).where(Slot.estabelecimento_id == ids["est"]))
            await limpeza.execute(delete(Cliente).where(Cliente.estabelecimento_id == ids["est"]))
            await limpeza.execute(
                delete(ProfissionalEstabelecimento).where(ProfissionalEstabelecimento.profissional_id == ids["prof"])
            )
            for sql in (
                "delete from profissionais where id = :prof",
                "delete from especialidades where id = :esp",
                "delete from licencas where estabelecimento_id = :est",
                "delete from estabelecimentos where id = :est",
            ):
                await limpeza.execute(text(sql), ids)
            await limpeza.commit()


# ---------------------------------------------------------------- agendamento pela equipe / chat


async def test_agendar_slot_ocupado_devolve_409_com_a_mensagem_do_produto(db_session, async_client):
    est, esp, prof, cliente, slot = await _cenario(db_session)
    outro = await criar_cliente(db_session, est, nome="Joao Souza")
    await criar_atendimento(db_session, slot, outro, prof)

    resposta = await async_client.post(
        "/v1/agenda/atendimentos",
        json=dict(slot_id=slot.id, cliente_id=cliente.id, profissional_id=prof.id, especialidade_id=esp.id),
        headers=cabecalho(est),
    )

    assert resposta.status_code == 409
    assert resposta.json()["detail"] == "Esse horário acabou de ser ocupado"


async def test_slot_ocupado_so_no_banco_tambem_barra(db_session):
    """O objeto carregado pode estar velho (DISPONIVEL) enquanto o banco já diz AGENDADO: vale o banco."""
    est, esp, prof, cliente, slot = await _cenario(db_session)
    await _ocupar_so_no_banco(db_session, slot.id)
    assert slot.status == SlotStatus.DISPONIVEL  # velho

    with pytest.raises(SlotIndisponivelError):
        await AgendaService(db_session).agendar_consulta(_pedido(slot, cliente, prof, esp), est.id)
    assert await _total_atendimentos(db_session, slot.id) == 0


async def test_profissional_desativado_na_unidade_nao_pode_ser_agendado(db_session):
    est, esp, prof, cliente, slot = await _cenario(db_session)
    await db_session.execute(
        update(ProfissionalEstabelecimento)
        .where(ProfissionalEstabelecimento.profissional_id == prof.id)
        .values(ativo=False)
    )

    with pytest.raises(SlotNaoEncontradoError):
        await AgendaService(db_session).agendar_consulta(_pedido(slot, cliente, prof, esp), est.id)
    await db_session.refresh(slot)
    assert slot.status == SlotStatus.DISPONIVEL


# ---------------------------------------------------------------- índices únicos


async def test_indice_unico_barra_dois_atendimentos_ativos_no_mesmo_slot(db_session):
    est, esp, prof, cliente, slot = await _cenario(db_session)
    outro = await criar_cliente(db_session, est, nome="Joao Souza")
    await criar_atendimento(db_session, slot, cliente, prof)

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await criar_atendimento(db_session, slot, outro, prof)


async def test_atendimento_cancelado_nao_segura_o_slot_no_indice(db_session):
    est, esp, prof, cliente, slot = await _cenario(db_session)
    outro = await criar_cliente(db_session, est, nome="Joao Souza")
    await criar_atendimento(db_session, slot, cliente, prof, status=AtendimentoStatus.CANCELADA)

    novo = await criar_atendimento(db_session, slot, outro, prof)

    assert novo.id is not None


async def test_cpf_unico_por_unidade_mas_repetivel_entre_unidades(db_session):
    est = await criar_estabelecimento(db_session)
    outra = await criar_estabelecimento(db_session)
    cpf = (await criar_cliente(db_session, est)).cpf
    await criar_cliente(db_session, outra, cpf=cpf)  # outra unidade pode

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await criar_cliente(db_session, est, cpf=cpf)


# ---------------------------------------------------------------- fila de espera


async def test_fila_nao_oferece_horario_que_alguem_acabou_de_agendar(db_session):
    """A lista de disponíveis estava velha: o slot já foi agendado. processar_fila não o reescreve."""
    est, esp, prof, cliente, slot = await _cenario(db_session)
    db_session.add(FilaEspera(
        cliente_id=cliente.id, estabelecimento_id=est.id, especialidade_id=esp.id,
        status=FilaEsperaStatus.AGUARDANDO,
    ))
    await db_session.flush()
    await _ocupar_so_no_banco(db_session, slot.id)
    whatsapp = Caixa()

    resultado = await nas_unidades_do_teste(processar_fila, db_session, RedisFalso(), enviar=whatsapp)

    assert whatsapp.enviadas == []
    assert resultado["notificados"] == 0
    status = (await db_session.execute(select(Slot.status).where(Slot.id == slot.id))).scalar_one()
    assert status == SlotStatus.AGENDADO


async def test_fila_devolve_o_horario_se_o_envio_falhar(db_session):
    est, esp, prof, cliente, slot = await _cenario(db_session)
    db_session.add(FilaEspera(
        cliente_id=cliente.id, estabelecimento_id=est.id, especialidade_id=esp.id,
        status=FilaEsperaStatus.AGUARDANDO,
    ))
    await db_session.flush()

    await nas_unidades_do_teste(processar_fila, db_session, RedisFalso(), enviar=Caixa(sucesso=False))

    status = (await db_session.execute(select(Slot.status).where(Slot.id == slot.id))).scalar_one()
    assert status == SlotStatus.DISPONIVEL


async def test_fila_aceitar_oferta_so_agenda_se_o_slot_ainda_estiver_reservado(db_session):
    est, esp, prof, cliente, slot = await _cenario(db_session)  # slot DISPONIVEL: a reserva já tinha vencido
    entrada = FilaEspera(
        cliente_id=cliente.id, estabelecimento_id=est.id, especialidade_id=esp.id,
        status=FilaEsperaStatus.NOTIFICADO, slot_ofertado_id=slot.id,
    )
    db_session.add(entrada)
    await db_session.flush()

    resposta, _ = await responder_oferta_fila(db_session, entrada.id, "1")

    assert "não está mais disponível" in resposta
    assert entrada.status == FilaEsperaStatus.AGUARDANDO
    assert await _total_atendimentos(db_session, slot.id) == 0


async def test_fila_aceitar_oferta_agenda_o_slot_reservado(db_session):
    est, esp, prof, cliente, slot = await _cenario(db_session)
    slot.status = SlotStatus.RESERVADO
    entrada = FilaEspera(
        cliente_id=cliente.id, estabelecimento_id=est.id, especialidade_id=esp.id,
        status=FilaEsperaStatus.NOTIFICADO, slot_ofertado_id=slot.id,
    )
    db_session.add(entrada)
    await db_session.flush()

    resposta, _ = await responder_oferta_fila(db_session, entrada.id, "1")

    assert "confirmado" in resposta.lower()
    await db_session.refresh(slot)
    assert slot.status == SlotStatus.AGENDADO and slot.reservado_em is None
    assert await _total_atendimentos(db_session, slot.id) == 1


# ---------------------------------------------------------------- reagendamento


async def _oferta(db, est, cliente, prof, slot):
    slot_original = await criar_slot(db, est, prof)
    original = await criar_atendimento(db, slot_original, cliente, prof)
    oferta = ReagendamentoOferta(
        atendimento_id=original.id, cliente_id=cliente.id, estabelecimento_id=est.id,
        slot_ids=[slot.id], status=ReagendamentoStatus.PENDENTE,
    )
    db.add(oferta)
    await db.flush()
    return oferta


async def test_reagendamento_nao_aceita_slot_que_ja_foi_ocupado(db_session):
    est, esp, prof, cliente, slot = await _cenario(db_session)
    oferta = await _oferta(db_session, est, cliente, prof, slot)
    await _ocupar_so_no_banco(db_session, slot.id)

    texto, encerrada = await responder_reagendamento(db_session, oferta.id, "1", avisar=AsyncMock())

    assert encerrada and "acabaram de ser ocupados" in texto
    assert oferta.status == ReagendamentoStatus.SEM_HORARIO
    assert await _total_atendimentos(db_session, slot.id) == 0


async def test_reagendamento_aceito_toma_o_slot(db_session):
    est, esp, prof, cliente, slot = await _cenario(db_session)
    oferta = await _oferta(db_session, est, cliente, prof, slot)

    await responder_reagendamento(db_session, oferta.id, "1", avisar=AsyncMock())

    assert oferta.status == ReagendamentoStatus.ACEITA
    await db_session.refresh(slot)
    assert slot.status == SlotStatus.AGENDADO
    assert await _total_atendimentos(db_session, slot.id) == 1


# ---------------------------------------------------------------- limpeza de reservas


async def test_limpeza_solta_so_reserva_vencida_e_sem_atendimento_ativo(db_session):
    est, esp, prof, cliente, _ = await _cenario(db_session)
    agora = datetime.now(timezone.utc)
    vencida = await criar_slot(db_session, est, prof, status=SlotStatus.RESERVADO)
    recente = await criar_slot(db_session, est, prof, status=SlotStatus.RESERVADO)
    com_atendimento = await criar_slot(db_session, est, prof, status=SlotStatus.RESERVADO)
    agendado = await criar_slot(db_session, est, prof)
    vencida.reservado_em = agora - timedelta(minutes=90)
    recente.reservado_em = agora - timedelta(minutes=5)
    com_atendimento.reservado_em = agora - timedelta(minutes=90)
    await criar_atendimento(db_session, agendado, cliente, prof)
    # inconsistência: RESERVADO vencido mas com atendimento ativo (nunca pode ser solto)
    db_session.add(Atendimento(
        slot_id=com_atendimento.id, cliente_id=cliente.id, profissional_id=prof.id,
        especialidade_id=esp.id, tipo=AtendimentoTipo.EXTERNO, canal_origem=AtendimentoCanal.PORTAL,
        estabelecimento_id=est.id,
    ))
    await db_session.flush()

    liberados = await _limpar_slots_reservados(db_session, estabelecimento_id=est.id)

    assert liberados == 1
    estados = {
        s.id: s.status
        for s in (await db_session.execute(
            select(Slot).where(Slot.id.in_([vencida.id, recente.id, com_atendimento.id, agendado.id]))
            .execution_options(populate_existing=True)
        )).scalars()
    }
    assert estados[vencida.id] == SlotStatus.DISPONIVEL
    assert estados[recente.id] == SlotStatus.RESERVADO
    assert estados[com_atendimento.id] == SlotStatus.RESERVADO
    assert estados[agendado.id] == SlotStatus.AGENDADO


def test_limpeza_de_reservas_esta_agendada_e_a_que_cancelava_agendamentos_nao_existe():
    tarefas = {item["task"] for item in celery_app.conf.beat_schedule.values()}
    assert "app.workers.slot_cleanup.limpar_slots_reservados" in tarefas
    assert not any("limpar_slots_expirados" in nome for nome in celery_app.tasks)


# ---------------------------------------------------------------- CPF duplicado (T166, rodada de correção 1)


async def test_cadastrar_cpf_ja_existente_na_unidade_devolve_409_sem_vazar_dados(db_session, async_client):
    est = await criar_estabelecimento(db_session)
    existente = await criar_cliente(db_session, est, nome="Maria Existente")

    resposta = await async_client.post(
        "/v1/clientes/", json={"cpf": existente.cpf, "nome": "Outra Pessoa"}, headers=cabecalho(est)
    )

    assert resposta.status_code == 409
    assert resposta.json()["detail"] == "CPF já cadastrado nesta unidade"
    assert "Maria" not in resposta.text and str(existente.id) not in resposta.text


async def test_mesmo_cpf_em_outra_unidade_continua_podendo_cadastrar(db_session, async_client):
    est = await criar_estabelecimento(db_session)
    outra = await criar_estabelecimento(db_session)
    existente = await criar_cliente(db_session, est)

    resposta = await async_client.post(
        "/v1/clientes/", json={"cpf": existente.cpf, "nome": "Mesma Pessoa"}, headers=cabecalho(outra)
    )

    assert resposta.status_code == 201


async def test_corrida_no_cadastro_vira_409_pelo_indice(db_session):
    """A checagem prévia não viu o outro pedido: o índice único barra e o serviço traduz para o erro de CPF."""
    from unittest.mock import patch

    from app.schemas.cliente import ClienteCreate
    from app.services.cliente_service import ClienteCpfDuplicadoError, ClienteService

    est = await criar_estabelecimento(db_session)
    existente = await criar_cliente(db_session, est)

    with patch.object(ClienteService, "buscar_por_cpf", AsyncMock(return_value=None)):
        with pytest.raises(ClienteCpfDuplicadoError):
            await ClienteService(db_session).criar(ClienteCreate(cpf=existente.cpf, nome="Corrida"), est.id)
    # a sessão continua utilizável depois do savepoint desfeito
    assert (await db_session.execute(select(func.count()).select_from(Cliente))).scalar_one() >= 1


async def test_inserir_ou_reler_devolve_o_cliente_que_ganhou_a_corrida(db_session):
    from app.services.cliente_service import inserir_ou_reler

    est = await criar_estabelecimento(db_session)
    vencedor = await criar_cliente(db_session, est)
    perdedor = Cliente(cpf=vencedor.cpf, nome="Perdedor", estabelecimento_id=est.id)

    resultado = await inserir_ou_reler(db_session, perdedor)

    assert resultado.id == vencedor.id


async def test_integrity_error_de_outro_indice_no_agendamento_nao_vira_horario_ocupado(db_session):
    """Só o índice do slot vira horário ocupado; outro erro de integridade sobe como erro de verdade."""
    from unittest.mock import patch

    est, esp, prof, cliente, slot = await _cenario(db_session)
    erro = IntegrityError("insert", {}, Exception("violates constraint outro_indice"))

    with patch("app.services.agenda_service.tomar_slot", AsyncMock(side_effect=erro)):
        with pytest.raises(IntegrityError):
            await AgendaService(db_session).agendar_consulta(_pedido(slot, cliente, prof, esp), est.id)
