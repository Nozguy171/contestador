"""add driver name and phone to orders

Revision ID: d5c4f6b8a0e2
Revises: c3d2e5a7b9f1
Create Date: 2026-12-01 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "d5c4f6b8a0e2"
down_revision = "c3d2e5a7b9f1"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("driver_name", sa.String(120), nullable=True))
        batch_op.add_column(sa.Column("driver_phone", sa.String(32), nullable=True))


def downgrade():
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("driver_phone")
        batch_op.drop_column("driver_name")
