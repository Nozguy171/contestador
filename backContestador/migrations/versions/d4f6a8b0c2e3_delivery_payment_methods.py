"""payment methods accepted for delivery orders

Revision ID: d4f6a8b0c2e3
Revises: c8e2a4f6b9d1
Create Date: 2026-11-26 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "d4f6a8b0c2e3"
down_revision = "c8e2a4f6b9d1"
branch_labels = None
depends_on = None


def upgrade():
    # NULL keeps the old behaviour: delivery accepts the same methods as the counter.
    op.add_column("business_settings", sa.Column("delivery_payment_methods", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("business_settings", "delivery_payment_methods")
