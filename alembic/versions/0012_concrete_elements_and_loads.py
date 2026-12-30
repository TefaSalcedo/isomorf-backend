"""Add the mat foundation element type.

Revision ID: 0012_concrete_elements_and_loads
Revises: 0011_structural_analysis
"""

from alembic import op

revision = '0012_concrete_elements_and_loads'
down_revision = '0011_structural_analysis'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE element_type ADD VALUE IF NOT EXISTS 'mat_foundation'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    pass
