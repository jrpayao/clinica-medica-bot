"""g32_t175_triagem_de_risco

Revision ID: a175c0de7e5a
Revises: 8170cee1bf3a
Create Date: 2026-12-14 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a175c0de7e5a'
down_revision: Union[str, None] = '8170cee1bf3a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDICE = "uq_casos_aberto_por_paciente_modalidade"
ENCERRADOS = "'CONCLUIDO', 'ENCERRADO_SEM_CONDUTA', 'CONVERTIDO', 'BLOQUEADO_RISCO', 'CANCELADO'"


def upgrade() -> None:
    op.add_column("casos", sa.Column("queixa", sa.Text(), nullable=True))
    op.create_index(
        INDICE,
        "casos",
        ["cliente_id", "estabelecimento_id", "modalidade"],
        unique=True,
        postgresql_where=sa.text(f"status NOT IN ({ENCERRADOS})"),
    )


def downgrade() -> None:
    op.drop_index(INDICE, table_name="casos")
    op.drop_column("casos", "queixa")
