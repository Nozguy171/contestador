"""add per-call provider usage and costs

Revision ID: b3d5f7a9c1e2
Revises: 9a41c8d75e20
Create Date: 2026-11-24 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "b3d5f7a9c1e2"
down_revision = "9a41c8d75e20"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("call_logs", sa.Column("gemini_input_tokens", sa.Integer(), nullable=True))
    op.add_column("call_logs", sa.Column("gemini_output_tokens", sa.Integer(), nullable=True))
    op.add_column("call_logs", sa.Column("gemini_cost_usd", sa.Numeric(12, 6), nullable=True))
    op.add_column("call_logs", sa.Column("twilio_cost_usd", sa.Numeric(12, 6), nullable=True))


def downgrade():
    op.drop_column("call_logs", "twilio_cost_usd")
    op.drop_column("call_logs", "gemini_cost_usd")
    op.drop_column("call_logs", "gemini_output_tokens")
    op.drop_column("call_logs", "gemini_input_tokens")
