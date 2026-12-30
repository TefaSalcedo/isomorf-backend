"""Store structural analysis run snapshots.

Revision ID: 0011_structural_analysis
Revises: 0010_annotations
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = '0011_structural_analysis'
down_revision = '0010_annotations'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'analysis_runs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('document_revision', sa.Integer(), server_default='0', nullable=False),
        sa.Column('design_code', sa.String(30), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('summary', postgresql.JSONB(), nullable=False),
        sa.Column('analytical_model', postgresql.JSONB(), nullable=False),
        sa.Column('results', postgresql.JSONB(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_analysis_runs_project_id', 'analysis_runs', ['project_id'])


def downgrade() -> None:
    op.drop_index('ix_analysis_runs_project_id', table_name='analysis_runs')
    op.drop_table('analysis_runs')
