from app.extensions import db
from app.models.base import SerializerMixin, TimestampMixin

INVOICE_PENDING = "pending"
INVOICE_PAID = "paid"


class BusinessInvoice(TimestampMixin, SerializerMixin, db.Model):
    """A closed month, frozen with the price, exchange rate and costs in effect when it was closed."""

    __tablename__ = "business_invoices"

    id = db.Column(db.Integer, primary_key=True)
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    month = db.Column(db.String(7), nullable=False)
    calls = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    minutes = db.Column(db.Numeric(10, 1), nullable=False, default=0, server_default="0")
    orders = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    base_mxn = db.Column(db.Numeric(10, 2), nullable=False)
    usage_mxn = db.Column(db.Numeric(10, 2), nullable=False)
    total_mxn = db.Column(db.Numeric(10, 2), nullable=False)
    provider_mxn = db.Column(db.Numeric(10, 2), nullable=False, default=0, server_default="0")
    usd_mxn = db.Column(db.Numeric(10, 4), nullable=False)
    markup = db.Column(db.Numeric(6, 3), nullable=False)
    status = db.Column(db.String(16), nullable=False, default=INVOICE_PENDING, server_default=INVOICE_PENDING)
    due_on = db.Column(db.Date, nullable=False)
    paid_at = db.Column(db.DateTime(timezone=True), nullable=True)
    payment_method = db.Column(db.String(32), nullable=True)
    payment_reference = db.Column(db.String(120), nullable=True)

    business = db.relationship("Business", backref=db.backref("invoices", cascade="all, delete-orphan", passive_deletes=True))

    __table_args__ = (
        db.UniqueConstraint("business_id", "month", name="uq_business_invoices_business_month"),
        db.CheckConstraint("status IN ('pending', 'paid')", name="ck_business_invoices_status"),
    )


class ExchangeRate(db.Model, SerializerMixin):
    __tablename__ = "exchange_rates"

    id = db.Column(db.Integer, primary_key=True)
    month = db.Column(db.String(7), nullable=False, unique=True)
    usd_mxn = db.Column(db.Numeric(10, 4), nullable=False)
    source = db.Column(db.String(16), nullable=False, default="manual", server_default="manual")
    created_at = db.Column(db.DateTime(timezone=True), server_default=db.func.now(), nullable=False)


class AdminAccessLog(db.Model, SerializerMixin):
    """Each time a platform admin opens a business panel they do not belong to."""

    __tablename__ = "admin_access_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    business_id = db.Column(db.Integer, db.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    email = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), server_default=db.func.now(), nullable=False)
