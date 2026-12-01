"""bot behaviour: rush hour, channel commissions, auto sold-out, upsell, order estimate

Revision ID: b2e1d4f6a8c0
Revises: a1f0c3e5b7d9
Create Date: 2026-12-01 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "b2e1d4f6a8c0"
down_revision = "a1f0c3e5b7d9"
branch_labels = None
depends_on = None


def upgrade():
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    with op.batch_alter_table("business_settings") as batch_op:
        batch_op.add_column(sa.Column("busy_until", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("busy_extra_minutes", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("channel_commissions", json_type, nullable=True))
        # There is no payment gateway: new businesses must not offer online payment.
        batch_op.alter_column("accept_online", server_default=sa.false())
        batch_op.alter_column("timezone", server_default="America/Tijuana")
    # Baja California (INEGI state 02) runs on Pacific time; Mexico City time puts the bot's clock 2 h off.
    op.execute(
        "UPDATE business_settings SET timezone = 'America/Tijuana' "
        "WHERE timezone = 'America/Mexico_City' "
        "AND business_id IN (SELECT id FROM businesses WHERE state_code = '02')"
    )
    with op.batch_alter_table("products") as batch_op:
        batch_op.add_column(sa.Column("auto_sold_out", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(sa.Column("estimated_minutes", sa.Integer(), nullable=True))
    with op.batch_alter_table("order_items") as batch_op:
        batch_op.add_column(sa.Column("is_upsell", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    with op.batch_alter_table("order_items") as batch_op:
        batch_op.drop_column("is_upsell")
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_column("estimated_minutes")
    with op.batch_alter_table("products") as batch_op:
        batch_op.drop_column("auto_sold_out")
    with op.batch_alter_table("business_settings") as batch_op:
        batch_op.alter_column("timezone", server_default="America/Mexico_City")
        batch_op.alter_column("accept_online", server_default=sa.true())
        batch_op.drop_column("channel_commissions")
        batch_op.drop_column("busy_extra_minutes")
        batch_op.drop_column("busy_until")
