"""Add spline and polygon element types.

Revision ID: 0013_geometry
Revises: 0012_concrete_elements_and_loads
"""

from alembic import op

revision = '0013_geometry'
down_revision = '0012_concrete_elements_and_loads'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE element_type ADD VALUE IF NOT EXISTS 'spline'")
    op.execute("ALTER TYPE element_type ADD VALUE IF NOT EXISTS 'polygon'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    pass
