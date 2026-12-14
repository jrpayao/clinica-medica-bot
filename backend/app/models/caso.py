"""Models do caso (G32): avaliação clínica paga sem horário marcado, por unidade e modalidade."""

import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class ModalidadeCaso(str, enum.Enum):
    ASSINCRONA = "ASSINCRONA"  # questionário; o médico responde dentro do prazo
    CHAT = "CHAT"  # conversa de texto ao vivo com um médico disponível


class StatusCaso(str, enum.Enum):
    TRIAGEM = "TRIAGEM"
    AGUARDANDO_PAGAMENTO = "AGUARDANDO_PAGAMENTO"
    NA_FILA = "NA_FILA"
    EM_AVALIACAO = "EM_AVALIACAO"
    AGUARDANDO_PACIENTE = "AGUARDANDO_PACIENTE"
    CONCLUIDO = "CONCLUIDO"
    ENCERRADO_SEM_CONDUTA = "ENCERRADO_SEM_CONDUTA"
    CONVERTIDO = "CONVERTIDO"
    BLOQUEADO_RISCO = "BLOQUEADO_RISCO"
    CANCELADO = "CANCELADO"


class ModalidadeUnidade(Base, TimestampMixin):
    """Configuração de uma modalidade em uma unidade. Sem linha = desligada, com os valores padrão."""

    __tablename__ = "modalidades_unidade"
    __table_args__ = (
        UniqueConstraint("estabelecimento_id", "modalidade", name="uq_modalidade_unidade"),
        CheckConstraint("preco_centavos > 0", name="ck_modalidade_preco_positivo"),
        CheckConstraint("prazo_horas > 0", name="ck_modalidade_prazo_positivo"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    estabelecimento_id: Mapped[int] = mapped_column(
        ForeignKey("estabelecimentos.id"), nullable=False, index=True
    )
    modalidade: Mapped[ModalidadeCaso] = mapped_column(
        Enum(ModalidadeCaso, name="modalidade_caso"), nullable=False
    )
    ativa: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    preco_centavos: Mapped[int] = mapped_column(Integer, nullable=False)
    prazo_horas: Mapped[int] = mapped_column(Integer, nullable=False)
    termo_versao: Mapped[str] = mapped_column(String(20), default="1", server_default="1", nullable=False)


class Caso(Base, TimestampMixin):
    """Avaliação clínica sem slot. O preço e o prazo são cópias da configuração no momento da criação."""

    __tablename__ = "casos"
    __table_args__ = (
        Index("ix_casos_estabelecimento_status", "estabelecimento_id", "status"),
        # Um paciente tem no máximo um caso aberto por unidade e modalidade
        Index(
            "uq_casos_aberto_por_paciente_modalidade",
            "cliente_id",
            "estabelecimento_id",
            "modalidade",
            unique=True,
            postgresql_where=text(
                "status NOT IN ('CONCLUIDO', 'ENCERRADO_SEM_CONDUTA', 'CONVERTIDO', 'BLOQUEADO_RISCO', 'CANCELADO')"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    estabelecimento_id: Mapped[int] = mapped_column(
        ForeignKey("estabelecimentos.id"), nullable=False, index=True
    )
    cliente_id: Mapped[int] = mapped_column(ForeignKey("clientes.id"), nullable=False, index=True)
    profissional_id: Mapped[int | None] = mapped_column(
        ForeignKey("profissionais.id"), nullable=True, index=True
    )
    modalidade: Mapped[ModalidadeCaso] = mapped_column(
        Enum(ModalidadeCaso, name="modalidade_caso", create_type=False), nullable=False
    )
    status: Mapped[StatusCaso] = mapped_column(
        Enum(StatusCaso, name="status_caso"), default=StatusCaso.TRIAGEM, nullable=False, index=True
    )
    preco_centavos: Mapped[int] = mapped_column(Integer, nullable=False)
    prazo_horas: Mapped[int] = mapped_column(Integer, nullable=False)
    prazo_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    primeira_avaliacao: Mapped[bool] = mapped_column(Boolean, nullable=False)
    queixa: Mapped[str | None] = mapped_column(Text, nullable=True)
    triagem_aprovada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consentimento_termo_versao: Mapped[str | None] = mapped_column(String(20), nullable=True)
    consentimento_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consentimento_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    risco_categoria: Mapped[str | None] = mapped_column(String(40), nullable=True)
    alerta_risco: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    motivo_encerramento: Mapped[str | None] = mapped_column(Text, nullable=True)
    pago_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CasoStatusHistorico(Base):
    """Trilha de auditoria das transições de um caso (de que status para qual, quando)."""

    __tablename__ = "caso_status_historico"

    id: Mapped[int] = mapped_column(primary_key=True)
    caso_id: Mapped[int] = mapped_column(
        ForeignKey("casos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status_anterior: Mapped[StatusCaso | None] = mapped_column(
        Enum(StatusCaso, name="status_caso", create_type=False), nullable=True
    )
    status_novo: Mapped[StatusCaso] = mapped_column(
        Enum(StatusCaso, name="status_caso", create_type=False), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
