"""T174 — modalidades por unidade e máquina de estados do caso."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.atendimento import AtendimentoStatus
from app.models.caso import Caso, CasoStatusHistorico, ModalidadeCaso, StatusCaso
from app.services import caso_service
from app.services.caso_service import (
    CasoErro,
    ConsentimentoInvalidoError,
    ModalidadeIndisponivelError,
    TransicaoInvalidaError,
)
from tests.fabrica import (
    criar_atendimento,
    criar_cliente,
    criar_especialidade,
    criar_estabelecimento,
    criar_profissional,
    criar_slot,
)

ASSINCRONA = ModalidadeCaso.ASSINCRONA
CHAT = ModalidadeCaso.CHAT


async def _caso_ativo(db, modalidade=ASSINCRONA, **cfg):
    est = await criar_estabelecimento(db)
    cliente = await criar_cliente(db, est)
    await caso_service.salvar_config(
        db, est.id, modalidade, ativa=True,
        preco_centavos=cfg.get("preco_centavos", 9990), prazo_horas=cfg.get("prazo_horas", 24),
        termo_versao=cfg.get("termo_versao", "1"),
    )
    caso = await caso_service.criar_caso(db, cliente, modalidade)
    return est, cliente, caso


async def _preparar_ate(db, caso, destino: StatusCaso):
    """Leva o caso pelo caminho feliz até o status pedido."""
    est_id = caso.estabelecimento_id
    if destino == StatusCaso.TRIAGEM:
        return
    agora = datetime.now(UTC)
    if destino in (StatusCaso.BLOQUEADO_RISCO, StatusCaso.CANCELADO):
        await caso_service.transicionar(db, caso, destino)
        return
    caso.triagem_aprovada_em = agora
    await caso_service.registrar_consentimento(db, caso, "127.0.0.1")
    await caso_service.transicionar(db, caso, StatusCaso.AGUARDANDO_PAGAMENTO)
    if destino == StatusCaso.AGUARDANDO_PAGAMENTO:
        return
    await caso_service.transicionar(db, caso, StatusCaso.NA_FILA)
    if destino == StatusCaso.NA_FILA:
        return
    esp = await criar_especialidade(db, await _est(db, est_id))
    prof = await criar_profissional(db, await _est(db, est_id), esp)
    await caso_service.transicionar(db, caso, StatusCaso.EM_AVALIACAO, profissional_id=prof.id)
    if destino == StatusCaso.EM_AVALIACAO:
        return
    if destino == StatusCaso.AGUARDANDO_PACIENTE:
        await caso_service.transicionar(db, caso, StatusCaso.AGUARDANDO_PACIENTE)
        return
    if destino == StatusCaso.CONCLUIDO:
        await caso_service.transicionar(db, caso, StatusCaso.CONCLUIDO)
    elif destino == StatusCaso.CONVERTIDO:
        await caso_service.transicionar(db, caso, StatusCaso.CONVERTIDO)
    elif destino == StatusCaso.ENCERRADO_SEM_CONDUTA:
        await caso_service.transicionar(
            db, caso, StatusCaso.ENCERRADO_SEM_CONDUTA, motivo_encerramento="Fora do escopo"
        )


async def _est(db, est_id):
    from app.models.estabelecimento import EstabelecimentoSaude

    return await db.get(EstabelecimentoSaude, est_id)


# ── Configuração ─────────────────────────────────────────────────────────────

async def test_config_sem_linha_devolve_padroes_desligados(db_session):
    est = await criar_estabelecimento(db_session)
    config = await caso_service.obter_config(db_session, est.id)
    assert config[ASSINCRONA].ativa is False
    assert (config[ASSINCRONA].preco_centavos, config[ASSINCRONA].prazo_horas) == (9990, 24)
    assert (config[CHAT].preco_centavos, config[CHAT].prazo_horas) == (14990, 1)
    assert config[CHAT].termo_versao == "1"
    # padrão não é gravado até o PUT
    from app.models.caso import ModalidadeUnidade

    linhas = (await db_session.execute(select(ModalidadeUnidade))).scalars().all()
    assert [m for m in linhas if m.estabelecimento_id == est.id] == []


async def test_salvar_config_faz_upsert(db_session):
    est = await criar_estabelecimento(db_session)
    await caso_service.salvar_config(db_session, est.id, CHAT, True, 20000, 2, "2")
    await caso_service.salvar_config(db_session, est.id, CHAT, False, 21000, 3, "3")
    config = await caso_service.obter_config(db_session, est.id)
    assert config[CHAT].ativa is False
    assert (config[CHAT].preco_centavos, config[CHAT].prazo_horas, config[CHAT].termo_versao) == (21000, 3, "3")
    assert config[ASSINCRONA].ativa is False


# ── Criação ──────────────────────────────────────────────────────────────────

async def test_criar_caso_com_modalidade_inativa_falha(db_session):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    with pytest.raises(ModalidadeIndisponivelError) as exc:
        await caso_service.criar_caso(db_session, cliente, ASSINCRONA)
    assert "Modalidade indisponível nesta unidade" in str(exc.value)
    assert isinstance(exc.value, CasoErro)


async def test_criar_caso_copia_preco_e_prazo_e_comeca_em_triagem(db_session):
    _, _, caso = await _caso_ativo(db_session, CHAT, preco_centavos=15500, prazo_horas=2)
    assert caso.status == StatusCaso.TRIAGEM
    assert (caso.preco_centavos, caso.prazo_horas) == (15500, 2)
    assert caso.prazo_em is None


async def test_criar_caso_e_idempotente_para_caso_aberto(db_session):
    est, cliente, caso = await _caso_ativo(db_session)
    de_novo = await caso_service.criar_caso(db_session, cliente, ASSINCRONA)
    assert de_novo.id == caso.id
    await caso_service.salvar_config(db_session, est.id, CHAT, True, 14990, 1, "1")
    outra = await caso_service.criar_caso(db_session, cliente, CHAT)
    assert outra.id != caso.id


async def test_caso_terminal_permite_criar_outro(db_session):
    _, cliente, caso = await _caso_ativo(db_session)
    await caso_service.transicionar(db_session, caso, StatusCaso.CANCELADO)
    novo = await caso_service.criar_caso(db_session, cliente, ASSINCRONA)
    assert novo.id != caso.id


async def test_primeira_avaliacao_verdadeira_sem_historico(db_session):
    _, _, caso = await _caso_ativo(db_session)
    assert caso.primeira_avaliacao is True


async def test_primeira_avaliacao_falsa_com_atendimento_realizado(db_session):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    esp = await criar_especialidade(db_session, est)
    prof = await criar_profissional(db_session, est, esp)
    slot = await criar_slot(db_session, est, prof)
    await criar_atendimento(db_session, slot, cliente, prof, status=AtendimentoStatus.REALIZADA)
    await caso_service.salvar_config(db_session, est.id, ASSINCRONA, True, 9990, 24, "1")
    caso = await caso_service.criar_caso(db_session, cliente, ASSINCRONA)
    assert caso.primeira_avaliacao is False


async def test_primeira_avaliacao_atendimento_nao_realizado_nao_conta(db_session):
    est = await criar_estabelecimento(db_session)
    cliente = await criar_cliente(db_session, est)
    esp = await criar_especialidade(db_session, est)
    prof = await criar_profissional(db_session, est, esp)
    slot = await criar_slot(db_session, est, prof)
    await criar_atendimento(db_session, slot, cliente, prof, status=AtendimentoStatus.AGENDADA)
    await caso_service.salvar_config(db_session, est.id, ASSINCRONA, True, 9990, 24, "1")
    caso = await caso_service.criar_caso(db_session, cliente, ASSINCRONA)
    assert caso.primeira_avaliacao is True


async def test_primeira_avaliacao_falsa_com_caso_concluido(db_session):
    est, cliente, caso = await _caso_ativo(db_session)
    await _preparar_ate(db_session, caso, StatusCaso.CONCLUIDO)
    novo = await caso_service.criar_caso(db_session, cliente, ASSINCRONA)
    assert novo.primeira_avaliacao is False


# ── Transições ───────────────────────────────────────────────────────────────

PERMITIDAS = [
    (StatusCaso.TRIAGEM, StatusCaso.AGUARDANDO_PAGAMENTO),
    (StatusCaso.TRIAGEM, StatusCaso.BLOQUEADO_RISCO),
    (StatusCaso.TRIAGEM, StatusCaso.CANCELADO),
    (StatusCaso.AGUARDANDO_PAGAMENTO, StatusCaso.NA_FILA),
    (StatusCaso.AGUARDANDO_PAGAMENTO, StatusCaso.CANCELADO),
    (StatusCaso.NA_FILA, StatusCaso.EM_AVALIACAO),
    (StatusCaso.NA_FILA, StatusCaso.CANCELADO),
    (StatusCaso.EM_AVALIACAO, StatusCaso.AGUARDANDO_PACIENTE),
    (StatusCaso.EM_AVALIACAO, StatusCaso.CONCLUIDO),
    (StatusCaso.EM_AVALIACAO, StatusCaso.ENCERRADO_SEM_CONDUTA),
    (StatusCaso.EM_AVALIACAO, StatusCaso.CONVERTIDO),
    (StatusCaso.AGUARDANDO_PACIENTE, StatusCaso.EM_AVALIACAO),
]


@pytest.mark.parametrize(("origem", "destino"), PERMITIDAS)
async def test_transicoes_permitidas(db_session, origem, destino):
    _, _, caso = await _caso_ativo(db_session)
    await _preparar_ate(db_session, caso, origem)
    assert caso.status == origem
    campos = {}
    if destino == StatusCaso.EM_AVALIACAO and origem == StatusCaso.NA_FILA:
        est = await _est(db_session, caso.estabelecimento_id)
        prof = await criar_profissional(db_session, est, await criar_especialidade(db_session, est))
        campos["profissional_id"] = prof.id
    if destino == StatusCaso.ENCERRADO_SEM_CONDUTA:
        campos["motivo_encerramento"] = "Sem indicação"
    if destino == StatusCaso.AGUARDANDO_PAGAMENTO:
        caso.triagem_aprovada_em = datetime.now(UTC)
        await caso_service.registrar_consentimento(db_session, caso, "127.0.0.1")
    await caso_service.transicionar(db_session, caso, destino, **campos)
    assert caso.status == destino


@pytest.mark.parametrize(
    ("origem", "destino"),
    [
        (StatusCaso.TRIAGEM, StatusCaso.NA_FILA),
        (StatusCaso.TRIAGEM, StatusCaso.CONCLUIDO),
        (StatusCaso.AGUARDANDO_PAGAMENTO, StatusCaso.EM_AVALIACAO),
        (StatusCaso.NA_FILA, StatusCaso.CONCLUIDO),
        (StatusCaso.EM_AVALIACAO, StatusCaso.CANCELADO),
        (StatusCaso.EM_AVALIACAO, StatusCaso.NA_FILA),
        (StatusCaso.AGUARDANDO_PACIENTE, StatusCaso.CONCLUIDO),
        (StatusCaso.CONCLUIDO, StatusCaso.EM_AVALIACAO),
        (StatusCaso.CANCELADO, StatusCaso.TRIAGEM),
        (StatusCaso.BLOQUEADO_RISCO, StatusCaso.AGUARDANDO_PAGAMENTO),
        (StatusCaso.CONVERTIDO, StatusCaso.CONCLUIDO),
        (StatusCaso.ENCERRADO_SEM_CONDUTA, StatusCaso.CONCLUIDO),
    ],
)
async def test_transicoes_proibidas(db_session, origem, destino):
    _, _, caso = await _caso_ativo(db_session)
    await _preparar_ate(db_session, caso, origem)
    with pytest.raises(TransicaoInvalidaError):
        await caso_service.transicionar(db_session, caso, destino, motivo_encerramento="x")
    assert caso.status == origem


async def test_na_fila_define_pago_em_e_prazo_em(db_session):
    _, _, caso = await _caso_ativo(db_session, prazo_horas=24)
    await _preparar_ate(db_session, caso, StatusCaso.NA_FILA)
    assert caso.pago_em is not None
    assert caso.prazo_em == caso.pago_em + timedelta(hours=24)


async def test_encerrar_sem_conduta_exige_motivo(db_session):
    _, _, caso = await _caso_ativo(db_session)
    await _preparar_ate(db_session, caso, StatusCaso.EM_AVALIACAO)
    with pytest.raises(CasoErro):
        await caso_service.transicionar(db_session, caso, StatusCaso.ENCERRADO_SEM_CONDUTA)
    assert caso.status == StatusCaso.EM_AVALIACAO


async def test_em_avaliacao_exige_profissional(db_session):
    _, _, caso = await _caso_ativo(db_session)
    await _preparar_ate(db_session, caso, StatusCaso.NA_FILA)
    with pytest.raises(CasoErro):
        await caso_service.transicionar(db_session, caso, StatusCaso.EM_AVALIACAO)


async def test_pagamento_exige_triagem_e_consentimento(db_session):
    _, _, caso = await _caso_ativo(db_session)
    with pytest.raises(CasoErro):
        await caso_service.transicionar(db_session, caso, StatusCaso.AGUARDANDO_PAGAMENTO)
    caso.triagem_aprovada_em = datetime.now(UTC)
    with pytest.raises(CasoErro):  # falta o consentimento
        await caso_service.transicionar(db_session, caso, StatusCaso.AGUARDANDO_PAGAMENTO)


async def test_transicao_grava_historico(db_session):
    _, _, caso = await _caso_ativo(db_session)
    await caso_service.transicionar(db_session, caso, StatusCaso.CANCELADO)
    linhas = (
        await db_session.execute(select(CasoStatusHistorico).where(CasoStatusHistorico.caso_id == caso.id))
    ).scalars().all()
    assert [(h.status_anterior, h.status_novo) for h in linhas] == [(StatusCaso.TRIAGEM, StatusCaso.CANCELADO)]


# ── Consentimento ────────────────────────────────────────────────────────────

async def test_consentimento_antes_da_triagem_aprovada_falha(db_session):
    _, _, caso = await _caso_ativo(db_session)
    with pytest.raises(ConsentimentoInvalidoError):
        await caso_service.registrar_consentimento(db_session, caso, "10.0.0.1")
    assert caso.consentimento_em is None


async def test_consentimento_grava_versao_vigente_data_e_ip(db_session):
    est, _, caso = await _caso_ativo(db_session, termo_versao="3")
    caso.triagem_aprovada_em = datetime.now(UTC)
    await caso_service.registrar_consentimento(db_session, caso, "10.0.0.1")
    assert caso.consentimento_termo_versao == "3"
    assert caso.consentimento_ip == "10.0.0.1"
    assert caso.consentimento_em is not None


async def test_consentimento_fora_da_triagem_falha(db_session):
    _, _, caso = await _caso_ativo(db_session)
    await _preparar_ate(db_session, caso, StatusCaso.NA_FILA)
    with pytest.raises(ConsentimentoInvalidoError):
        await caso_service.registrar_consentimento(db_session, caso, "10.0.0.1")


# ── T175: consentimento único e caso aberto único ────────────────────────────

async def test_consentimento_nao_e_sobrescrito(db_session):
    _, _, caso = await _caso_ativo(db_session)
    caso.triagem_aprovada_em = datetime.now(UTC)
    await caso_service.registrar_consentimento(db_session, caso, "10.0.0.1")
    primeiro = caso.consentimento_em
    with pytest.raises(ConsentimentoInvalidoError):
        await caso_service.registrar_consentimento(db_session, caso, "10.0.0.2")
    assert caso.consentimento_ip == "10.0.0.1" and caso.consentimento_em == primeiro


async def test_banco_recusa_dois_casos_abertos_da_mesma_modalidade(db_session):
    from sqlalchemy.exc import IntegrityError

    _, cliente, caso = await _caso_ativo(db_session)
    duplicado = Caso(
        estabelecimento_id=caso.estabelecimento_id, cliente_id=cliente.id, modalidade=ASSINCRONA,
        status=StatusCaso.NA_FILA, preco_centavos=1, prazo_horas=1, primeira_avaliacao=True,
    )
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(duplicado)
            await db_session.flush()


async def test_banco_aceita_novo_caso_depois_de_terminal(db_session):
    _, cliente, caso = await _caso_ativo(db_session)
    await caso_service.transicionar(db_session, caso, StatusCaso.CANCELADO)
    outro = await caso_service.criar_caso(db_session, cliente, ASSINCRONA)
    assert outro.id != caso.id


async def test_criar_caso_perdendo_a_corrida_devolve_o_existente(db_session, monkeypatch):
    """O SELECT inicial nao ve o caso (outra requisicao o criou antes); o indice unico acusa e relemos."""
    _, cliente, caso = await _caso_ativo(db_session)
    original = caso_service._caso_aberto
    chamadas = []

    async def _primeira_vez_cega(db, cli, modalidade):
        chamadas.append(1)
        return None if len(chamadas) == 1 else await original(db, cli, modalidade)

    monkeypatch.setattr(caso_service, "_caso_aberto", _primeira_vez_cega)
    devolvido, criado = await caso_service.abrir_caso(db_session, cliente, ASSINCRONA)
    assert devolvido.id == caso.id and criado is False


# ── T175: quarentena de 24 h depois de um bloqueio por risco ─────────────────

async def _bloquear(db, caso, categoria="PSICOSE"):
    await caso_service.transicionar(db, caso, StatusCaso.BLOQUEADO_RISCO, risco_categoria=categoria, alerta_risco=True)


async def test_criar_caso_recusado_por_24h_apos_bloqueio_com_a_orientacao(db_session):
    from app.services.ia.triagem import orientacao_da_categoria

    est, cliente, caso = await _caso_ativo(db_session)
    await caso_service.salvar_config(db_session, est.id, CHAT, True, 14990, 1, "1")
    await _bloquear(db_session, caso, "PSICOSE")
    for modalidade in (ASSINCRONA, CHAT):
        with pytest.raises(CasoErro) as exc:
            await caso_service.criar_caso(db_session, cliente, modalidade)
        assert exc.value.mensagem == orientacao_da_categoria("PSICOSE")


async def test_criar_caso_liberado_apos_24h_do_bloqueio(db_session):
    from sqlalchemy import update

    from app.models.caso import CasoStatusHistorico

    _, cliente, caso = await _caso_ativo(db_session)
    await _bloquear(db_session, caso)
    await db_session.execute(
        update(CasoStatusHistorico)
        .where(CasoStatusHistorico.caso_id == caso.id)
        .values(created_at=datetime.now(UTC) - timedelta(hours=25))
    )
    novo = await caso_service.criar_caso(db_session, cliente, ASSINCRONA)
    assert novo.id != caso.id


async def test_bloqueio_de_um_paciente_nao_afeta_outro(db_session):
    est, _, caso = await _caso_ativo(db_session)
    await _bloquear(db_session, caso)
    outro = await criar_cliente(db_session, est, nome="Outro")
    novo = await caso_service.criar_caso(db_session, outro, ASSINCRONA)
    assert novo.status == StatusCaso.TRIAGEM
