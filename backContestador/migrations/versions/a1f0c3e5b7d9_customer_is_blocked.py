"""block prank callers per business

Revision ID: a1f0c3e5b7d9
Revises: d4f6a8b0c2e3
Create Date: 2026-12-01 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "a1f0c3e5b7d9"
down_revision = "d4f6a8b0c2e3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "customers",
        sa.Column("is_blocked", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade():
    op.drop_column("customers", "is_blocked")
