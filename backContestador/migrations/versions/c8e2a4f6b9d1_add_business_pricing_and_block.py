"""add per-business pricing override and account block

Revision ID: c8e2a4f6b9d1
Revises: b3d5f7a9c1e2
Create Date: 2026-11-24 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "c8e2a4f6b9d1"
down_revision = "b3d5f7a9c1e2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("businesses", sa.Column("pricing_base_mxn", sa.Numeric(10, 2), nullable=True))
    op.add_column("businesses", sa.Column("pricing_markup", sa.Numeric(6, 3), nullable=True))
    op.add_column("businesses", sa.Column("is_blocked", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("businesses", sa.Column("blocked_message", sa.Text(), nullable=True))
    op.add_column("businesses", sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("businesses", "blocked_at")
    op.drop_column("businesses", "blocked_message")
    op.drop_column("businesses", "is_blocked")
    op.drop_column("businesses", "pricing_markup")
    op.drop_column("businesses", "pricing_base_mxn")
