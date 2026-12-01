from datetime import datetime, timedelta, timezone
from decimal import Decimal

from flask import Blueprint, current_app, g, request
from sqlalchemy import or_

from app.extensions import db
from app.models import Order
from app.models.enums import ChangedByType, OrderStatus, OrderType, PaymentMethod
from app.services.customers import get_or_create_customer
from app.services.inventory import InventoryStockError, apply_order_inventory_transition
from app.services.orders import (
    OrderValidationError,
    append_status_history,
    create_order_from_quote,
    quote_voice_order,
    serialize_order,
    validate_order_status_transition,
)
from app.services.owner_panel import (
    APP_CHANNELS,
    KITCHEN_ACTIVE_STATUSES,
    cash_report,
    change_due,
    local_day_bounds,
    make_driver_token,
    verify_driver_token,
)
from app.utils.auth import require_business
from app.utils.responses import error, success

bp = Blueprint("orders", __name__, url_prefix="/api/v1/orders")
public_bp = Blueprint("public_delivery", __name__, url_prefix="/api/v1/public/delivery")


def _business_timezone(business):
    return getattr(business.settings, "timezone", None) if business.settings else None


@bp.get("")
@require_business()
def list_orders():
    query = Order.query.filter_by(business_id=g.current_business.id)

    status = request.args.get("status")
    if status:
        query = query.filter_by(status=status)

    order_type = request.args.get("type")
    if order_type:
        query = query.filter_by(type=order_type)

    phone_number = request.args.get("phone_number")
    if phone_number:
        query = query.filter(Order.phone_number.ilike(f"%{phone_number}%"))

    source = request.args.get("source")
    if source:
        query = query.filter_by(source=source)

    if request.args.get("scope") == "kitchen":
        # Kitchen only needs today's orders plus anything still open from the last 24 h, not the whole history.
        day_start, _, _ = local_day_bounds(_business_timezone(g.current_business))
        query = query.filter(
            or_(
                Order.created_at >= day_start,
                Order.status.in_(KITCHEN_ACTIVE_STATUSES) & (Order.created_at >= datetime.now(timezone.utc) - timedelta(hours=24)),
            )
        )

    items = query.order_by(Order.id.desc()).all()
    return success([serialize_order(item) for item in items])


@bp.get("/<int:order_id>")
@require_business()
def get_order(order_id):
    item = Order.query.filter_by(id=order_id, business_id=g.current_business.id).first()
    if not item:
        return error("Order not found", 404)
    return success(serialize_order(item))


@bp.post("")
@require_business("agent")
def create_order():
    data = request.get_json(silent=True) or {}
    items_payload = data.get("items", [])
    if not items_payload:
        return error("items are required", 400)
    required = ["type", "payment_method"]
    missing = [field for field in required if not data.get(field)]
    if missing:
        return error(f"Missing required fields: {', '.join(missing)}", 400)
    source = str(data.get("source") or "pos").strip().lower()
    if source not in {"pos", "kiosk", *APP_CHANNELS}:
        return error("source must be pos, kiosk, didi, rappi or uber", 400)
    customer_name = str(data.get("customer_name") or "Mostrador").strip() or "Mostrador"
    phone_number = str(data.get("phone_number") or "MOSTRADOR").strip() or "MOSTRADOR"
    cart = [
        {
            "product_id": item.get("product_id"),
            "quantity": item.get("quantity", 1),
            "modifier_ids": item.get("modifier_ids", []),
            "notes": item.get("notes"),
        }
        for item in items_payload
    ]
    checkout = {
        "customer_name": customer_name,
        "order_type": data.get("type"),
        "payment_method": data.get("payment_method"),
        "cash_change_for": data.get("cash_change_for"),
        "delivery_address": data.get("delivery_address"),
        "notes": data.get("notes"),
    }
    try:
        quote = quote_voice_order(business=g.current_business, cart=cart, checkout=checkout)
    except OrderValidationError as exc:
        return error(str(exc), 400)
    order = create_order_from_quote(
        business=g.current_business,
        quote=quote,
        phone_number=phone_number,
        source=source,
        changed_by_user_id=g.current_user.id,
        changed_by_label=g.current_user.name,
    )
    db.session.commit()
    return success(serialize_order(order), "Order created", 201)


@bp.post("/quote")
@require_business("agent")
def quote_order():
    data = request.get_json(silent=True) or {}
    items_payload = data.get("items", [])
    if not items_payload:
        return error("items are required", 400)
    cart = [
        {
            "product_id": item.get("product_id"),
            "quantity": item.get("quantity", 1),
            "modifier_ids": item.get("modifier_ids", []),
            "notes": item.get("notes"),
        }
        for item in items_payload
    ]
    checkout = {
        "customer_name": str(data.get("customer_name") or "Mostrador").strip() or "Mostrador",
        "order_type": data.get("type"),
        "payment_method": data.get("payment_method"),
        "cash_change_for": data.get("cash_change_for"),
        "delivery_address": data.get("delivery_address"),
        "notes": data.get("notes"),
    }
    try:
        quote = quote_voice_order(business=g.current_business, cart=cart, checkout=checkout)
    except OrderValidationError as exc:
        return error(str(exc), 400)
    return success(quote)


@bp.put("/<int:order_id>")
@require_business("agent")
def update_order(order_id):
    item = Order.query.filter_by(
        id=order_id,
        business_id=g.current_business.id,
    ).with_for_update().first()
    if not item:
        return error("Order not found", 404)

    data = request.get_json(silent=True) or {}
    for field in [
        "customer_name",
        "phone_number",
        "type",
        "delivery_fee",
        "delivery_address",
        "notes",
        "payment_method",
        "cash_change_for",
        "ai_call_summary",
        "transcript_preview",
        "call_log_id",
        "driver_name",
        "driver_phone",
    ]:
        if field in data:
            value = data[field]
            if field == "type":
                value = OrderType(value)
            if field == "payment_method":
                value = PaymentMethod(value)
            if field in {"driver_name", "driver_phone"}:
                value = " ".join(str(value or "").split())[: 120 if field == "driver_name" else 32] or None
            setattr(item, field, value)

    if "status" in data and data["status"] != item.status.value:
        try:
            next_status = OrderStatus(data["status"])
        except ValueError:
            return error("El estado del pedido no es válido.", 400)
        try:
            next_status = validate_order_status_transition(item, next_status)
        except OrderValidationError as exc:
            return error(str(exc), 409)
        try:
            apply_order_inventory_transition(
                item,
                next_status.value,
                changed_by_user_id=g.current_user.id,
                changed_by_label=g.current_user.name,
            )
        except InventoryStockError as exc:
            db.session.rollback()
            return error(str(exc), 409)
        item.status = next_status
        append_status_history(
            item,
            data["status"],
            changed_by_type=ChangedByType.USER,
            changed_by_user_id=g.current_user.id,
            changed_by_label=g.current_user.name,
        )

    if "customer_name" in data or "phone_number" in data:
        item.customer = get_or_create_customer(
            business_id=item.business_id,
            phone_number=item.phone_number,
            name=item.customer_name,
            last_order_at=item.created_at,
        )

    db.session.commit()
    return success(serialize_order(item), "Order updated")


@bp.get("/cash-report")
@require_business("agent")
def get_cash_report():
    try:
        start, end, day = local_day_bounds(_business_timezone(g.current_business), request.args.get("date") or None)
    except ValueError:
        return error("La fecha no es válida.", 400)
    orders = Order.query.filter(
        Order.business_id == g.current_business.id,
        Order.created_at >= start,
        Order.created_at < end,
    ).all()
    settings = g.current_business.settings
    # Channel commissions (%) live in settings when configured; missing means no net column.
    commissions = getattr(settings, "channel_commissions", None) or {}
    report = cash_report(orders, commissions if isinstance(commissions, dict) else {})
    report["date"] = day.isoformat()
    return success(report)


@bp.post("/<int:order_id>/driver-link")
@require_business("agent")
def create_driver_link(order_id):
    item = Order.query.filter_by(id=order_id, business_id=g.current_business.id).first()
    if not item:
        return error("Order not found", 404)
    if not item.driver_name:
        return error("Primero asigna un repartidor.", 409)
    return success({"token": make_driver_token(item, current_app.config["SECRET_KEY"])})


def _order_from_driver_token(token):
    return verify_driver_token(token, current_app.config["SECRET_KEY"], lambda order_id: db.session.get(Order, order_id))


def _serialize_driver_view(order):
    return {
        "folio": order.folio,
        "business_name": order.business.name if order.business else None,
        "business_phone": order.business.phone if order.business else None,
        "customer_name": order.customer_name,
        "phone_number": order.phone_number,
        "status": order.status.value,
        "type": order.type.value,
        "delivery_address": order.delivery_address,
        "delivery_references": order.delivery_references,
        "notes": order.notes,
        "payment_method": order.payment_method.value,
        "total": str(order.total),
        "cash_change_for": str(order.cash_change_for) if order.cash_change_for is not None else None,
        "change_due": str(change_due(order)),
        "driver_name": order.driver_name,
        "items": [
            {"name": line.name_snapshot, "quantity": line.quantity, "modifiers": [mod.name_snapshot for mod in line.modifiers]}
            for line in order.items
        ],
    }


@public_bp.get("/<token>")
def get_driver_view(token):
    order = _order_from_driver_token(token)
    if not order:
        return error("Esta liga ya no es válida.", 404)
    return success(_serialize_driver_view(order))


@public_bp.post("/<token>/delivered")
def mark_driver_delivered(token):
    order = _order_from_driver_token(token)
    if not order:
        return error("Esta liga ya no es válida.", 404)
    if order.status == OrderStatus.DELIVERED:
        return success(_serialize_driver_view(order))
    try:
        next_status = validate_order_status_transition(order, OrderStatus.DELIVERED)
    except OrderValidationError as exc:
        return error(str(exc), 409)
    label = f"Repartidor {order.driver_name}"[:120]
    try:
        apply_order_inventory_transition(order, next_status.value, changed_by_label=label)
    except InventoryStockError as exc:
        db.session.rollback()
        return error(str(exc), 409)
    order.status = next_status
    append_status_history(order, next_status, changed_by_type=ChangedByType.USER, changed_by_label=label)
    db.session.commit()
    return success(_serialize_driver_view(order), "Order delivered")
