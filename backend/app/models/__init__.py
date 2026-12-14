"""Importa todos os models para garantir que o mapper SQLAlchemy resolva
os relacionamentos lazy (strings em relationship()).

Ordem importa: base → entidades sem FK → entidades com FK → junction tables.
"""

from app.models.atendimento import (
    Atendimento,
    AtendimentoCanal,
    AtendimentoStatus,
    AtendimentoTipo,
    AtendimentoUrgencia,
    MotivoCancelamento,
)
from app.models.atendimento_historico import AtendimentoStatusHistorico
from app.models.avaliacao import Avaliacao, AvaliacaoCanal
from app.models.auditoria import AuditoriaAcao, TipoAuditoria
from app.models.base import Base, TimestampMixin
from app.models.caso import Caso, CasoStatusHistorico, ModalidadeCaso, ModalidadeUnidade, StatusCaso
from app.models.escala import EscalaResposta
from app.models.cliente import Cliente, ModalidadePagamento
from app.models.cliente_convenio import ClienteConvenio
from app.models.config_plataforma import ConfigPlataforma
from app.models.convenio import Convenio
from app.models.convenio_plano import ConvenioPlano
from app.models.especialidade import Especialidade
from app.models.estabelecimento import EstabelecimentoSaude, TipoEstabelecimento
from app.models.fila_espera import FilaEspera, FilaEsperaStatus
from app.models.licenca import Licenca, LicencaStatus
from app.models.profissional import Profissional
from app.models.profissional_estabelecimento import ProfissionalEstabelecimento
from app.models.reagendamento import ReagendamentoOferta, ReagendamentoStatus
from app.models.rede_estabelecimento import RedeEstabelecimentos
from app.models.sessao_chat import SessaoChat
from app.models.sessao_historico import SessaoHistorico
from app.models.slot import Slot, SlotStatus
from app.models.teleconsulta import (
    DocumentoClinico,
    Modalidade,
    PapelTimbrado,
    RegistroClinico,
    Teleconsulta,
    TipoDocumento,
)
from app.models.tipo_atendimento import TipoAtendimento, profissional_tipo_atendimentos
from app.models.token_usage import TokenUsage
from app.models.usuario import Usuario, UsuarioRole

__all__ = [
    "EscalaResposta",
    "Caso",
    "CasoStatusHistorico",
    "ModalidadeCaso",
    "ModalidadeUnidade",
    "StatusCaso",
    "Atendimento",
    "AtendimentoCanal",
    "AtendimentoStatus",
    "AtendimentoTipo",
    "AtendimentoUrgencia",
    "AtendimentoStatusHistorico",
    "MotivoCancelamento",
    "Avaliacao",
    "AvaliacaoCanal",
    "ReagendamentoOferta",
    "ReagendamentoStatus",
    "AuditoriaAcao",
    "TipoAuditoria",
    "Base",
    "TimestampMixin",
    "Cliente",
    "ModalidadePagamento",
    "ClienteConvenio",
    "ConfigPlataforma",
    "Convenio",
    "ConvenioPlano",
    "Especialidade",
    "EstabelecimentoSaude",
    "TipoEstabelecimento",
    "FilaEspera",
    "FilaEsperaStatus",
    "Licenca",
    "LicencaStatus",
    "Profissional",
    "ProfissionalEstabelecimento",
    "RedeEstabelecimentos",
    "SessaoChat",
    "SessaoHistorico",
    "Slot",
    "SlotStatus",
    "TipoAtendimento",
    "DocumentoClinico",
    "Modalidade",
    "PapelTimbrado",
    "RegistroClinico",
    "Teleconsulta",
    "TipoDocumento",
    "profissional_tipo_atendimentos",
    "TokenUsage",
    "Usuario",
    "UsuarioRole",
]
