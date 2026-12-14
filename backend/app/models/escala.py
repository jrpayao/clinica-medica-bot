"""Respostas de escalas validadas de um caso (T176). Uma linha por (caso, escala)."""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EscalaResposta(Base):
    __tablename__ = "escalas_respostas"
    __table_args__ = (UniqueConstraint("caso_id", "escala", name="uq_escala_resposta_caso_escala"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    caso_id: Mapped[int] = mapped_column(ForeignKey("casos.id", ondelete="CASCADE"), nullable=False, index=True)
    estabelecimento_id: Mapped[int] = mapped_column(ForeignKey("estabelecimentos.id"), nullable=False)
    escala: Mapped[str] = mapped_column(String(20), nullable=False)
    respostas: Mapped[list[int]] = mapped_column(JSON, nullable=False)
    pontuacao: Mapped[int] = mapped_column(Integer, nullable=False)
    faixa: Mapped[str] = mapped_column(String(40), nullable=False)
    risco: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
