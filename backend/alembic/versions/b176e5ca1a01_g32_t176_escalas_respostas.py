"""g32_t176_escalas_respostas

Revision ID: b176e5ca1a01
Revises: a175c0de7e5a
Create Date: 2026-12-14 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b176e5ca1a01'
down_revision: Union[str, None] = 'a175c0de7e5a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "escalas_respostas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("caso_id", sa.Integer(), nullable=False),
        sa.Column("estabelecimento_id", sa.Integer(), nullable=False),
        sa.Column("escala", sa.String(length=20), nullable=False),
        sa.Column("respostas", sa.JSON(), nullable=False),
        sa.Column("pontuacao", sa.Integer(), nullable=False),
        sa.Column("faixa", sa.String(length=40), nullable=False),
        sa.Column("risco", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["caso_id"], ["casos.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["estabelecimento_id"], ["estabelecimentos.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("caso_id", "escala", name="uq_escala_resposta_caso_escala"),
    )
    op.create_index(op.f("ix_escalas_respostas_caso_id"), "escalas_respostas", ["caso_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_escalas_respostas_caso_id"), table_name="escalas_respostas")
    op.drop_table("escalas_respostas")
