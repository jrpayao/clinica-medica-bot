"""G31/T166: um unico atendimento ativo por slot, CPF unico por unidade e indices de consulta

Revision ID: 9c4e7a1d5b82
Revises: 8b2d5f0a3c74
Create Date: 2026-11-19
"""

from alembic import op

revision = '9c4e7a1d5b82'
down_revision = '8b2d5f0a3c74'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Cinto e suspensorio da reserva atomica: dois atendimentos ativos nunca ocupam o mesmo horario.
    # Cancelado libera o horario; os demais status (inclusive REALIZADA e FALTA) continuam ocupando.
    op.create_index(
        'uq_atendimentos_slot_ativo', 'atendimentos', ['slot_id'],
        unique=True, postgresql_where="status <> 'CANCELADA'",
    )
    op.create_index('ix_atendimentos_slot_id', 'atendimentos', ['slot_id'])
    op.create_index('ix_atendimentos_cliente_id', 'atendimentos', ['cliente_id'])
    op.create_index('ix_atendimentos_profissional_id', 'atendimentos', ['profissional_id'])
    op.create_index(
        'ix_slots_estabelecimento_data_status', 'slots', ['estabelecimento_id', 'data', 'status']
    )
    op.create_index('ix_token_usage_created_at', 'token_usage', ['created_at'])
    # Sem duplicados no banco no momento da migracao (verificado); a unicidade passa a valer
    op.create_index(
        'uq_clientes_cpf_estabelecimento', 'clientes', ['cpf', 'estabelecimento_id'], unique=True
    )


def downgrade() -> None:
    op.drop_index('uq_clientes_cpf_estabelecimento', table_name='clientes')
    op.drop_index('ix_token_usage_created_at', table_name='token_usage')
    op.drop_index('ix_slots_estabelecimento_data_status', table_name='slots')
    op.drop_index('ix_atendimentos_profissional_id', table_name='atendimentos')
    op.drop_index('ix_atendimentos_cliente_id', table_name='atendimentos')
    op.drop_index('ix_atendimentos_slot_id', table_name='atendimentos')
    op.drop_index('uq_atendimentos_slot_ativo', table_name='atendimentos')
