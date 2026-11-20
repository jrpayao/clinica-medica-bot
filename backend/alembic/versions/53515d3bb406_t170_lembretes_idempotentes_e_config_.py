"""t170_lembretes_idempotentes_e_config_plataforma

Revision ID: 53515d3bb406
Revises: a1d3f6b8c2e4
Create Date: 2026-11-19 22:19:54.425726

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '53515d3bb406'
down_revision: Union[str, None] = 'a1d3f6b8c2e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Marcadores de envio: cada lembrete (D-1 e H-2) sai uma única vez por atendimento
    op.add_column("atendimentos", sa.Column("lembrete_d1_enviado_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("atendimentos", sa.Column("lembrete_h2_enviado_em", sa.DateTime(timezone=True), nullable=True))
    # Ajustes globais persistidos (limites de billing), lidos pela API e pelo worker
    op.create_table(
        "configuracoes_plataforma",
        sa.Column("chave", sa.String(length=64), primary_key=True),
        sa.Column("valor", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("configuracoes_plataforma")
    op.drop_column("atendimentos", "lembrete_h2_enviado_em")
    op.drop_column("atendimentos", "lembrete_d1_enviado_em")
