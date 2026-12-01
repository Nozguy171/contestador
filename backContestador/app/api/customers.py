from flask import Blueprint, g, request

from app.extensions import db

from app.models import Customer
from app.services.customers import serialize_customer
from app.services.orders import serialize_order
from app.utils.auth import require_business
from app.utils.responses import error, success

bp = Blueprint("customers", __name__, url_prefix="/api/v1/customers")


@bp.get("")
@require_business()
def list_customers():
    customers = Customer.query.filter_by(business_id=g.current_business.id).all()
    payload = []
    for customer in customers:
        row = serialize_customer(customer)
        row["order_history"] = [serialize_order(order) for order in row["order_history"]]
        row["is_blocked"] = bool(customer.is_blocked)
        payload.append(row)
    payload.sort(key=lambda item: item["last_activity_at"] or "", reverse=True)
    return success(payload)


@bp.put("/<int:customer_id>/block")
@require_business("manager")
def set_customer_blocked(customer_id):
    """Block or unblock a caller; blocked numbers are rejected before the bot answers."""
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("blocked"), bool):
        return error("blocked debe ser true o false.", 400)
    customer = Customer.query.filter_by(id=customer_id, business_id=g.current_business.id).first()
    if not customer:
        return error("No encontramos ese cliente.", 404)
    customer.is_blocked = data["blocked"]
    db.session.commit()
    return success({"id": customer.id, "phone_number": customer.phone_number, "is_blocked": customer.is_blocked})
