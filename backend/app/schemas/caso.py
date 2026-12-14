"""Schemas da API de modalidades e casos (G32). Nenhuma resposta traz o CPF do paciente."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.models.caso import ModalidadeCaso, StatusCaso
from app.services.escalas import NOTA_FIXA


class ModalidadeConfigIn(BaseModel):
    ativa: bool
    preco_centavos: Annotated[int, Field(gt=0)]
    prazo_horas: Annotated[int, Field(ge=1, le=168)]
    termo_versao: Annotated[str, Field(min_length=1, max_length=20)] = "1"


class ModalidadeConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    modalidade: ModalidadeCaso
    ativa: bool
    preco_centavos: int
    prazo_horas: int
    termo_versao: str


class ModalidadePacienteOut(BaseModel):
    """O que o paciente vê de uma modalidade ativa: nome, preço e prazo."""

    model_config = ConfigDict(from_attributes=True)

    modalidade: ModalidadeCaso
    preco_centavos: int
    prazo_horas: int


class CasoCriarIn(BaseModel):
    modalidade: ModalidadeCaso


class CasoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    modalidade: ModalidadeCaso
    status: StatusCaso
    preco_centavos: int
    prazo_horas: int
    prazo_em: datetime | None
    primeira_avaliacao: bool
    triagem_aprovada_em: datetime | None
    consentimento_termo_versao: str | None
    consentimento_em: datetime | None
    pago_em: datetime | None
    created_at: datetime


class CasoEquipeOut(CasoOut):
    estabelecimento_id: int
    cliente_id: int
    cliente_nome: str
    profissional_id: int | None
    risco_categoria: str | None
    alerta_risco: bool
    motivo_encerramento: str | None


class SinaisTriagemIn(BaseModel):
    ideacao_suicida: bool
    alucinacoes: bool
    agitacao_sem_dormir: bool  # dias sem dormir com muita energia
    intoxicacao: bool  # uso recente de álcool, drogas ou excesso de medicamento
    emergencia_fisica: bool  # dor no peito, falta de ar, desmaio, sangramento intenso, sinais de AVC


class TriagemIn(BaseModel):
    queixa: Annotated[str, Field(min_length=3, max_length=2000)]
    sinais: SinaisTriagemIn


class TriagemOut(BaseModel):
    bloqueado: bool
    categoria: str | None
    orientacao: str | None
    caso: CasoOut


class EscalaOpcaoOut(BaseModel):
    valor: int
    texto: str


class EscalaDefinicaoOut(BaseModel):
    codigo: str
    titulo: str
    instrucao: str
    itens: list[str]
    opcoes: list[EscalaOpcaoOut]


class EscalaRespostasIn(BaseModel):
    respostas: list[StrictInt]


class EscalaResultadoOut(BaseModel):
    escala: str
    pontuacao: int
    faixa: str
    risco: bool
    itens_marcados: int | None = None
    nota: str
    orientacao: str | None = None


class EscalaEquipeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    escala: str
    pontuacao: int
    faixa: str
    risco: bool
    nota: str = NOTA_FIXA
    created_at: datetime
