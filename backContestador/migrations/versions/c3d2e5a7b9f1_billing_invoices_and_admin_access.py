"""monthly invoices, exchange rates and admin access log

Revision ID: c3d2e5a7b9f1
Revises: b2e1d4f6a8c0
Create Date: 2026-12-01 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "c3d2e5a7b9f1"
down_revision = "b2e1d4f6a8c0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "business_invoices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("calls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("minutes", sa.Numeric(10, 1), nullable=False, server_default="0"),
        sa.Column("orders", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("base_mxn", sa.Numeric(10, 2), nullable=False),
        sa.Column("usage_mxn", sa.Numeric(10, 2), nullable=False),
        sa.Column("total_mxn", sa.Numeric(10, 2), nullable=False),
        sa.Column("provider_mxn", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.Column("usd_mxn", sa.Numeric(10, 4), nullable=False),
        sa.Column("markup", sa.Numeric(6, 3), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payment_method", sa.String(32), nullable=True),
        sa.Column("payment_reference", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("business_id", "month", name="uq_business_invoices_business_month"),
        sa.CheckConstraint("status IN ('pending', 'paid')", name="ck_business_invoices_status"),
    )
    op.create_index("ix_business_invoices_business_id", "business_invoices", ["business_id"])
    op.create_table(
        "exchange_rates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("month", sa.String(7), nullable=False, unique=True),
        sa.Column("usd_mxn", sa.Numeric(10, 4), nullable=False),
        sa.Column("source", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "admin_access_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_admin_access_logs_user_id", "admin_access_logs", ["user_id"])
    op.create_index("ix_admin_access_logs_business_id", "admin_access_logs", ["business_id"])


def downgrade():
    op.drop_index("ix_admin_access_logs_business_id", table_name="admin_access_logs")
    op.drop_index("ix_admin_access_logs_user_id", table_name="admin_access_logs")
    op.drop_table("admin_access_logs")
    op.drop_table("exchange_rates")
    op.drop_index("ix_business_invoices_business_id", table_name="business_invoices")
    op.drop_table("business_invoices")
