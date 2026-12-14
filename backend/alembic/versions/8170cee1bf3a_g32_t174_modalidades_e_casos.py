"""g32_t174_modalidades_e_casos

Revision ID: 8170cee1bf3a
Revises: 53515d3bb406
Create Date: 2026-12-14 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '8170cee1bf3a'
down_revision: Union[str, None] = '53515d3bb406'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STATUS = (
    "TRIAGEM", "AGUARDANDO_PAGAMENTO", "NA_FILA", "EM_AVALIACAO", "AGUARDANDO_PACIENTE",
    "CONCLUIDO", "ENCERRADO_SEM_CONDUTA", "CONVERTIDO", "BLOQUEADO_RISCO", "CANCELADO",
)


def upgrade() -> None:
    modalidade = postgresql.ENUM("ASSINCRONA", "CHAT", name="modalidade_caso", create_type=False)
    status = postgresql.ENUM(*STATUS, name="status_caso", create_type=False)
    modalidade.create(op.get_bind(), checkfirst=True)
    status.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "modalidades_unidade",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("estabelecimento_id", sa.Integer(), sa.ForeignKey("estabelecimentos.id"), nullable=False),
        sa.Column("modalidade", modalidade, nullable=False),
        sa.Column("ativa", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("preco_centavos", sa.Integer(), nullable=False),
        sa.Column("prazo_horas", sa.Integer(), nullable=False),
        sa.Column("termo_versao", sa.String(length=20), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("estabelecimento_id", "modalidade", name="uq_modalidade_unidade"),
        sa.CheckConstraint("preco_centavos > 0", name="ck_modalidade_preco_positivo"),
        sa.CheckConstraint("prazo_horas > 0", name="ck_modalidade_prazo_positivo"),
    )
    op.create_index("ix_modalidades_unidade_estabelecimento_id", "modalidades_unidade", ["estabelecimento_id"])

    op.create_table(
        "casos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("estabelecimento_id", sa.Integer(), sa.ForeignKey("estabelecimentos.id"), nullable=False),
        sa.Column("cliente_id", sa.Integer(), sa.ForeignKey("clientes.id"), nullable=False),
        sa.Column("profissional_id", sa.Integer(), sa.ForeignKey("profissionais.id"), nullable=True),
        sa.Column("modalidade", modalidade, nullable=False),
        sa.Column("status", status, nullable=False),
        sa.Column("preco_centavos", sa.Integer(), nullable=False),
        sa.Column("prazo_horas", sa.Integer(), nullable=False),
        sa.Column("prazo_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("primeira_avaliacao", sa.Boolean(), nullable=False),
        sa.Column("triagem_aprovada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consentimento_termo_versao", sa.String(length=20), nullable=True),
        sa.Column("consentimento_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consentimento_ip", sa.String(length=64), nullable=True),
        sa.Column("risco_categoria", sa.String(length=40), nullable=True),
        sa.Column("alerta_risco", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("motivo_encerramento", sa.Text(), nullable=True),
        sa.Column("pago_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_casos_estabelecimento_id", "casos", ["estabelecimento_id"])
    op.create_index("ix_casos_cliente_id", "casos", ["cliente_id"])
    op.create_index("ix_casos_profissional_id", "casos", ["profissional_id"])
    op.create_index("ix_casos_status", "casos", ["status"])
    op.create_index("ix_casos_estabelecimento_status", "casos", ["estabelecimento_id", "status"])

    op.create_table(
        "caso_status_historico",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("caso_id", sa.Integer(), sa.ForeignKey("casos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status_anterior", status, nullable=True),
        sa.Column("status_novo", status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_caso_status_historico_caso_id", "caso_status_historico", ["caso_id"])


def downgrade() -> None:
    op.drop_table("caso_status_historico")
    op.drop_table("casos")
    op.drop_table("modalidades_unidade")
    op.execute("DROP TYPE status_caso")
    op.execute("DROP TYPE modalidade_caso")
