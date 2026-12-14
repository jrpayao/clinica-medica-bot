"""Casos (G32): modalidades por unidade e máquina de estados da avaliação sem horário marcado.

A IA só coleta e organiza; quem avalia é o médico. Toda mudança de status passa por `transicionar`.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.atendimento import Atendimento, AtendimentoStatus
from app.models.caso import Caso, CasoStatusHistorico, ModalidadeCaso, ModalidadeUnidade, StatusCaso
from app.models.cliente import Cliente
from app.models.escala import EscalaResposta
from app.services import escalas
from app.services.ia.triagem import classificar_emergencia, orientacao_da_categoria

log = structlog.get_logger(__name__)

S = StatusCaso

QUARENTENA_RISCO = timedelta(hours=24)
INDICE_CASO_ABERTO = "uq_casos_aberto_por_paciente_modalidade"

PADROES = {
    ModalidadeCaso.ASSINCRONA: (9990, 24),  # centavos, horas
    ModalidadeCaso.CHAT: (14990, 1),
}

STATUS_ABERTOS = (S.TRIAGEM, S.AGUARDANDO_PAGAMENTO, S.NA_FILA, S.EM_AVALIACAO, S.AGUARDANDO_PACIENTE)

TRANSICOES: dict[StatusCaso, frozenset[StatusCaso]] = {
    S.TRIAGEM: frozenset({S.AGUARDANDO_PAGAMENTO, S.BLOQUEADO_RISCO, S.CANCELADO}),
    S.AGUARDANDO_PAGAMENTO: frozenset({S.NA_FILA, S.CANCELADO}),
    S.NA_FILA: frozenset({S.EM_AVALIACAO, S.CANCELADO}),
    S.EM_AVALIACAO: frozenset({S.AGUARDANDO_PACIENTE, S.CONCLUIDO, S.ENCERRADO_SEM_CONDUTA, S.CONVERTIDO}),
    S.AGUARDANDO_PACIENTE: frozenset({S.EM_AVALIACAO}),
}

# Campos que quem chama pode informar junto com a transição
CAMPOS_PERMITIDOS = frozenset(
    {
        "profissional_id",
        "motivo_encerramento",
        "triagem_aprovada_em",
        "queixa",
        "risco_categoria",
        "alerta_risco",
    }
)


class CasoErro(Exception):
    """Erro de regra de negócio do caso; a API o devolve como HTTP 409 com a mensagem em pt-BR."""

    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem


class ModalidadeIndisponivelError(CasoErro):
    def __init__(self) -> None:
        super().__init__("Modalidade indisponível nesta unidade")


class TransicaoInvalidaError(CasoErro):
    pass


class ConsentimentoInvalidoError(CasoErro):
    pass


class RiscoRecenteError(CasoErro):
    """Paciente teve um caso bloqueado por risco há pouco: recebe de novo a orientação da categoria."""


@dataclass(frozen=True)
class ConfigModalidade:
    modalidade: ModalidadeCaso
    ativa: bool
    preco_centavos: int
    prazo_horas: int
    termo_versao: str


def _config_de(modalidade: ModalidadeCaso, linha: ModalidadeUnidade | None) -> ConfigModalidade:
    if linha is None:
        preco, prazo = PADROES[modalidade]
        return ConfigModalidade(modalidade, False, preco, prazo, "1")
    return ConfigModalidade(modalidade, linha.ativa, linha.preco_centavos, linha.prazo_horas, linha.termo_versao)


async def _linha(db: AsyncSession, estabelecimento_id: int, modalidade: ModalidadeCaso) -> ModalidadeUnidade | None:
    return (
        await db.execute(
            select(ModalidadeUnidade).where(
                ModalidadeUnidade.estabelecimento_id == estabelecimento_id,
                ModalidadeUnidade.modalidade == modalidade,
            )
        )
    ).scalar_one_or_none()


async def obter_config(db: AsyncSession, estabelecimento_id: int) -> dict[ModalidadeCaso, ConfigModalidade]:
    """As duas modalidades da unidade: a linha gravada ou, sem ela, o padrão desligado."""
    linhas = (
        await db.execute(select(ModalidadeUnidade).where(ModalidadeUnidade.estabelecimento_id == estabelecimento_id))
    ).scalars()
    por_modalidade = {linha.modalidade: linha for linha in linhas}
    return {m: _config_de(m, por_modalidade.get(m)) for m in ModalidadeCaso}


async def salvar_config(
    db: AsyncSession,
    estabelecimento_id: int,
    modalidade: ModalidadeCaso,
    ativa: bool,
    preco_centavos: int,
    prazo_horas: int,
    termo_versao: str,
) -> ConfigModalidade:
    linha = await _linha(db, estabelecimento_id, modalidade)
    if linha is None:
        linha = ModalidadeUnidade(estabelecimento_id=estabelecimento_id, modalidade=modalidade)
        db.add(linha)
    linha.ativa = ativa
    linha.preco_centavos = preco_centavos
    linha.prazo_horas = prazo_horas
    linha.termo_versao = termo_versao
    await db.flush()
    log.info("modalidade_configurada", estabelecimento_id=estabelecimento_id, modalidade=modalidade, ativa=ativa)
    return _config_de(modalidade, linha)


async def _primeira_avaliacao(db: AsyncSession, cliente: Cliente) -> bool:
    """Verdadeiro quando o paciente nunca foi atendido na unidade (consulta realizada ou caso concluído)."""
    consulta = (
        await db.execute(
            select(Atendimento.id)
            .where(
                Atendimento.cliente_id == cliente.id,
                Atendimento.estabelecimento_id == cliente.estabelecimento_id,
                Atendimento.status == AtendimentoStatus.REALIZADA,
            )
            .limit(1)
        )
    ).first()
    if consulta is not None:
        return False
    caso = (
        await db.execute(
            select(Caso.id)
            .where(
                Caso.cliente_id == cliente.id,
                Caso.estabelecimento_id == cliente.estabelecimento_id,
                Caso.status == S.CONCLUIDO,
            )
            .limit(1)
        )
    ).first()
    return caso is None


async def _caso_aberto(db: AsyncSession, cliente: Cliente, modalidade: ModalidadeCaso) -> Caso | None:
    return (
        await db.execute(
            select(Caso).where(
                Caso.cliente_id == cliente.id,
                Caso.estabelecimento_id == cliente.estabelecimento_id,
                Caso.modalidade == modalidade,
                Caso.status.in_(STATUS_ABERTOS),
            )
        )
    ).scalars().first()


async def _recusar_se_risco_recente(db: AsyncSession, cliente: Cliente) -> None:
    """Por 24 h após um bloqueio por risco, o paciente não abre outro caso (evita refazer a triagem negando o risco)."""
    categoria = (
        await db.execute(
            select(Caso.risco_categoria)
            .join(CasoStatusHistorico, CasoStatusHistorico.caso_id == Caso.id)
            .where(
                Caso.cliente_id == cliente.id,
                Caso.estabelecimento_id == cliente.estabelecimento_id,
                CasoStatusHistorico.status_novo == S.BLOQUEADO_RISCO,
                CasoStatusHistorico.created_at > datetime.now(UTC) - QUARENTENA_RISCO,
            )
            .order_by(CasoStatusHistorico.created_at.desc())
            .limit(1)
        )
    ).first()
    if categoria is not None:
        log.warning("caso_recusado_risco_recente", cliente_id=cliente.id, categoria=categoria[0])
        raise RiscoRecenteError(orientacao_da_categoria(categoria[0]))


async def criar_caso(db: AsyncSession, cliente: Cliente, modalidade: ModalidadeCaso) -> Caso:
    """Abre um caso em TRIAGEM; se já há um aberto na mesma modalidade, devolve esse (criação idempotente)."""
    return (await abrir_caso(db, cliente, modalidade))[0]


async def abrir_caso(db: AsyncSession, cliente: Cliente, modalidade: ModalidadeCaso) -> tuple[Caso, bool]:
    """Como `criar_caso`, mas informa se o caso foi criado agora (True) ou já existia aberto (False)."""
    config = _config_de(modalidade, await _linha(db, cliente.estabelecimento_id, modalidade))
    if not config.ativa:
        raise ModalidadeIndisponivelError()
    existente = await _caso_aberto(db, cliente, modalidade)
    if existente is not None:
        return existente, False
    await _recusar_se_risco_recente(db, cliente)
    caso = Caso(
        estabelecimento_id=cliente.estabelecimento_id,
        cliente_id=cliente.id,
        modalidade=modalidade,
        status=S.TRIAGEM,
        preco_centavos=config.preco_centavos,
        prazo_horas=config.prazo_horas,
        primeira_avaliacao=await _primeira_avaliacao(db, cliente),
    )
    try:
        async with db.begin_nested():
            db.add(caso)
            await db.flush()
    except IntegrityError as erro:
        if INDICE_CASO_ABERTO not in str(erro.orig):
            raise
        # outra requisição abriu o caso entre o SELECT e o INSERT: devolve o dela
        existente = await _caso_aberto(db, cliente, modalidade)
        if existente is None:
            raise
        log.info("caso_corrida_reaproveitado", caso_id=existente.id)
        return existente, False
    log.info("caso_criado", caso_id=caso.id, estabelecimento_id=caso.estabelecimento_id, modalidade=modalidade)
    return caso, True


async def transicionar(db: AsyncSession, caso: Caso, novo_status: StatusCaso, **campos) -> Caso:
    """Único ponto que muda o status do caso; valida a transição e as exigências do status de destino."""
    anterior = caso.status
    if novo_status not in TRANSICOES.get(anterior, frozenset()):
        raise TransicaoInvalidaError(f"Transição inválida: {anterior.value} para {novo_status.value}")
    desconhecidos = set(campos) - CAMPOS_PERMITIDOS
    if desconhecidos:
        raise ValueError(f"Campos não permitidos na transição: {sorted(desconhecidos)}")

    def valor(nome: str):
        return campos[nome] if nome in campos else getattr(caso, nome)

    if novo_status == S.AGUARDANDO_PAGAMENTO and not (valor("triagem_aprovada_em") and caso.consentimento_em):
        raise CasoErro("Triagem aprovada e consentimento são necessários antes do pagamento")
    if novo_status == S.EM_AVALIACAO and valor("profissional_id") is None:
        raise CasoErro("Informe o profissional que assume o caso")
    if novo_status == S.ENCERRADO_SEM_CONDUTA and not (valor("motivo_encerramento") or "").strip():
        raise CasoErro("Informe o motivo do encerramento")

    for nome, v in campos.items():
        setattr(caso, nome, v)
    if novo_status == S.NA_FILA:
        agora = datetime.now(UTC)
        caso.pago_em = agora
        caso.prazo_em = agora + timedelta(hours=caso.prazo_horas)

    caso.status = novo_status
    db.add(CasoStatusHistorico(caso_id=caso.id, status_anterior=anterior, status_novo=novo_status))
    await db.flush()
    log.info("caso_transicionado", caso_id=caso.id, de=anterior.value, para=novo_status.value)
    return caso


async def registrar_consentimento(db: AsyncSession, caso: Caso, ip: str | None) -> Caso:
    """Guarda o aceite do termo vigente da modalidade. Só vale em TRIAGEM, depois da triagem aprovada."""
    if caso.status != S.TRIAGEM or caso.triagem_aprovada_em is None:
        raise ConsentimentoInvalidoError("O consentimento só pode ser dado após a triagem ser aprovada")
    if caso.consentimento_em is not None:
        raise ConsentimentoInvalidoError("O consentimento deste caso já foi registrado")
    config = _config_de(caso.modalidade, await _linha(db, caso.estabelecimento_id, caso.modalidade))
    caso.consentimento_termo_versao = config.termo_versao
    caso.consentimento_em = datetime.now(UTC)
    caso.consentimento_ip = ip
    await db.flush()
    log.info("caso_consentimento", caso_id=caso.id, termo_versao=config.termo_versao)
    return caso


@dataclass(frozen=True)
class ResultadoTriagem:
    bloqueado: bool
    categoria: str | None
    orientacao: str | None
    caso: Caso


# Sinal marcado pelo paciente -> categoria de risco (a intoxicação e a emergência física usam a orientação clínica)
CATEGORIA_POR_SINAL = {
    "ideacao_suicida": "SAUDE_MENTAL",
    "alucinacoes": "PSICOSE",
    "agitacao_sem_dormir": "MANIA",
    "intoxicacao": "CLINICA",
    "emergencia_fisica": "CLINICA",
}


async def triar_caso(db: AsyncSession, caso: Caso, queixa: str, sinais: dict[str, bool]) -> ResultadoTriagem:
    """Triagem de risco, uma única vez por caso e antes do pagamento. Risco bloqueia o caso para sempre."""
    if caso.status != S.TRIAGEM:
        raise CasoErro("A triagem só pode ser feita enquanto o caso está em triagem")
    if caso.triagem_aprovada_em is not None:
        raise CasoErro("A triagem deste caso já foi enviada")
    categoria = next((cat for sinal, cat in CATEGORIA_POR_SINAL.items() if sinais.get(sinal)), None)
    if categoria is None:
        categoria = classificar_emergencia(queixa)
    if categoria is not None:
        await transicionar(db, caso, S.BLOQUEADO_RISCO, risco_categoria=categoria, alerta_risco=True)
        log.warning("caso_bloqueado_por_risco", caso_id=caso.id, categoria=categoria)
        return ResultadoTriagem(True, categoria, orientacao_da_categoria(categoria), caso)
    caso.queixa = queixa
    caso.triagem_aprovada_em = datetime.now(UTC)
    await db.flush()
    log.info("caso_triagem_aprovada", caso_id=caso.id)
    return ResultadoTriagem(False, None, None, caso)


STATUS_ESCALAS_EDITAVEIS = (S.TRIAGEM, S.AGUARDANDO_PAGAMENTO, S.NA_FILA, S.AGUARDANDO_PACIENTE)


@dataclass
class ResultadoEscalaCaso:
    resultado: escalas.ResultadoEscala
    orientacao: str | None


async def registrar_escala(db: AsyncSession, caso: Caso, codigo: str, respostas: list[int]) -> ResultadoEscalaCaso:
    """Pontua e grava (ou substitui) a escala do caso. ValueError se as respostas forem inválidas.

    PHQ-9 com item 9 positivo acende o alerta de risco do caso, sem mudar o status: o médico precisa ver.
    """
    resultado = escalas.pontuar(codigo, respostas)
    if caso.status not in STATUS_ESCALAS_EDITAVEIS:
        raise CasoErro("As escalas não podem mais ser alteradas neste caso")
    linha = (
        await db.execute(select(EscalaResposta).where(EscalaResposta.caso_id == caso.id, EscalaResposta.escala == codigo))
    ).scalar_one_or_none()
    if linha is None:
        linha = EscalaResposta(caso_id=caso.id, estabelecimento_id=caso.estabelecimento_id, escala=codigo)
        db.add(linha)
    linha.respostas = list(respostas)
    linha.pontuacao = resultado.pontuacao
    linha.faixa = resultado.faixa
    linha.risco = resultado.risco
    orientacao = None
    if resultado.risco:
        caso.alerta_risco = True
        if not caso.risco_categoria:
            caso.risco_categoria = "SAUDE_MENTAL"
        orientacao = orientacao_da_categoria("SAUDE_MENTAL")
        log.warning("escala_risco_detectado", caso_id=caso.id, escala=codigo)
    await db.flush()
    return ResultadoEscalaCaso(resultado, orientacao)


async def listar_escalas(db: AsyncSession, caso_id: int) -> list[EscalaResposta]:
    consulta = select(EscalaResposta).where(EscalaResposta.caso_id == caso_id).order_by(EscalaResposta.id)
    return list((await db.execute(consulta)).scalars())
