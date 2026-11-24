from datetime import datetime
from typing import Any

from app.extensions import db
from app.models import Customer
from app.utils.phone import normalize_phone_number


def get_or_create_customer(
    *,
    business_id: int,
    phone_number: str | None,
    name: str | None = None,
    last_call_at: datetime | None = None,
    last_order_at: datetime | None = None,
) -> Customer | None:
    normalized = normalize_phone_number(phone_number)
    if not normalized:
        return None

    customer = Customer.query.filter_by(
        business_id=business_id,
        phone_number=normalized,
    ).first()
    if not customer:
        customer = Customer(business_id=business_id, phone_number=normalized)
        db.session.add(customer)

    clean_name = (name or "").strip()
    if clean_name and (not customer.name or customer.name == "Cliente telefónico"):
        customer.name = clean_name
    if last_call_at and (not customer.last_call_at or last_call_at > customer.last_call_at):
        customer.last_call_at = last_call_at
    if last_order_at and (not customer.last_order_at or last_order_at > customer.last_order_at):
        customer.last_order_at = last_order_at
    return customer


def serialize_customer(customer: Customer) -> dict[str, Any]:
    orders = sorted(customer.orders, key=lambda item: item.created_at, reverse=True)
    calls = sorted(customer.call_logs, key=lambda item: item.start_time, reverse=True)
    total_spent = sum((order.total for order in orders), start=0)
    item_counts: dict[str, int] = {}
    for order in orders:
        for item in order.items:
            item_counts[item.name_snapshot] = item_counts.get(item.name_snapshot, 0) + item.quantity

    last_activity_candidates = [
        value
        for value in [customer.last_call_at, customer.last_order_at, customer.created_at]
        if value
    ]
    return {
        **customer.to_dict(),
        "customer_name": customer.name or "Cliente telefónico",
        "total_orders": len(orders),
        "total_calls": len(calls),
        "total_spent": str(total_spent),
        "average_order_value": str(total_spent / len(orders)) if orders else "0.00",
        "last_activity_at": max(last_activity_candidates).isoformat() if last_activity_candidates else None,
        "most_ordered_items": [
            name
            for name, _ in sorted(item_counts.items(), key=lambda item: (-item[1], item[0]))[:5]
        ],
        "addresses": list(dict.fromkeys(order.delivery_address for order in orders if order.delivery_address)),
        "order_history": orders,
    }


def customer_voice_profile(*, business_id: int, phone_number: str | None, limit: int = 20) -> dict | None:
    """What the bot may use to greet a returning caller: name, usual address, usual items, last order."""
    from collections import Counter

    from app.models import Order
    from app.models.enums import OrderStatus, OrderType

    normalized = normalize_phone_number(phone_number)
    if not normalized:
        return None
    customer = Customer.query.filter_by(business_id=business_id, phone_number=normalized).first()
    if not customer:
        return None
    orders = (
        Order.query.filter(
            Order.business_id == business_id,
            Order.customer_id == customer.id,
            Order.status != OrderStatus.CANCELLED,
        )
        .order_by(Order.created_at.desc())
        .limit(limit)
        .all()
    )
    if not orders:
        return {"name": customer.name, "orders_count": 0} if customer.name else None

    addresses: Counter = Counter()
    address_parts: dict[tuple, dict] = {}
    for order in orders:
        if order.type != OrderType.DELIVERY or not order.delivery_street_name:
            continue
        key = (
            (order.delivery_street_name or "").casefold(),
            (order.delivery_exterior_number or "").casefold(),
            (order.delivery_settlement_name or "").casefold(),
        )
        addresses[key] += 1
        address_parts.setdefault(key, {
            "street": order.delivery_street_name,
            "number": order.delivery_exterior_number,
            "colony": order.delivery_settlement_name,
            "city": order.delivery_locality,
            "references": order.delivery_references,
        })

    items: Counter = Counter()
    for order in orders:
        for item in order.items:
            items[item.name_snapshot] += item.quantity

    last = orders[0]
    usual_address = None
    if addresses:
        key, times = addresses.most_common(1)[0]
        usual_address = {**address_parts[key], "times_used": times}

    return {
        "name": customer.name or last.customer_name,
        "orders_count": len(orders),
        "last_order_at": last.created_at.date().isoformat() if last.created_at else None,
        "usual_order_type": Counter(order.type.value for order in orders).most_common(1)[0][0],
        "usual_payment_method": Counter(order.payment_method.value for order in orders).most_common(1)[0][0],
        "usual_address": usual_address,
        "favorite_items": [name for name, _ in items.most_common(3)],
        "last_order_items": [
            {
                "product_id": item.product_id,
                "name": item.name_snapshot,
                "quantity": item.quantity,
                "modifier_ids": [mod.product_modifier_id for mod in item.modifiers if mod.product_modifier_id],
                "modifiers": [mod.name_snapshot for mod in item.modifiers],
                "notes": item.notes,
            }
            for item in last.items
        ],
    }
