"""G31/T169: instancia do WhatsApp por unidade (liga o webhook a um estabelecimento)

Revision ID: a1d3f6b8c2e4
Revises: 9c4e7a1d5b82
Create Date: 2026-11-19
"""

import sqlalchemy as sa
from alembic import op

revision = 'a1d3f6b8c2e4'
down_revision = '9c4e7a1d5b82'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('estabelecimentos', sa.Column('whatsapp_instance', sa.String(length=100), nullable=True))
    op.create_unique_constraint('uq_estabelecimentos_whatsapp_instance', 'estabelecimentos', ['whatsapp_instance'])


def downgrade() -> None:
    op.drop_constraint('uq_estabelecimentos_whatsapp_instance', 'estabelecimentos', type_='unique')
    op.drop_column('estabelecimentos', 'whatsapp_instance')
