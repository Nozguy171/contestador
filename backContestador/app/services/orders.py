from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func

from app.extensions import db
from app.models import Order, OrderItem, OrderItemModifier, OrderStatusHistory, Product
from app.models.enums import ChangedByType, OrderStatus, OrderType, PaymentMethod
from app.services.customers import get_or_create_customer
from app.services.inventory import cart_stock_shortages
from app.services.promotions import calculate_best_promotion


class OrderValidationError(ValueError):
    pass


ORDER_STATUS_FLOWS = {
    OrderType.PICKUP: [
        OrderStatus.NEW,
        OrderStatus.CONFIRMED,
        OrderStatus.PREPARING,
        OrderStatus.READY,
        OrderStatus.DELIVERED,
    ],
    OrderType.DELIVERY: [
        OrderStatus.NEW,
        OrderStatus.CONFIRMED,
        OrderStatus.PREPARING,
        OrderStatus.READY,
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERED,
    ],
}


def validate_order_status_transition(order, next_status):
    next_status = OrderStatus(next_status) if isinstance(next_status, str) else next_status
    if order.status in {OrderStatus.DELIVERED, OrderStatus.CANCELLED}:
        raise OrderValidationError("Un pedido finalizado ya no puede cambiar de estado.")
    if next_status == OrderStatus.CANCELLED:
        return next_status
    flow = ORDER_STATUS_FLOWS[order.type]
    if order.status not in flow:
        raise OrderValidationError("El pedido tiene un estado incompatible con su tipo.")
    expected = flow[flow.index(order.status) + 1]
    if next_status != expected:
        labels = {
            OrderStatus.CONFIRMED: "confirmado",
            OrderStatus.PREPARING: "en preparación",
            OrderStatus.READY: "listo",
            OrderStatus.OUT_FOR_DELIVERY: "en camino",
            OrderStatus.DELIVERED: "entregado",
        }
        raise OrderValidationError(f"El siguiente estado permitido es {labels[expected]}.")
    return next_status


def serialize_order(order):
    payload = order.to_dict()
    payload["items"] = []
    payload["status_history"] = [item.to_dict() for item in order.status_history]
    for item in order.items:
        row = item.to_dict()
        row["modifiers"] = [modifier.to_dict() for modifier in item.modifiers]
        payload["items"].append(row)
    return payload


def generate_folio():
    return f"ORD-{uuid4().hex[:10].upper()}"


def _to_decimal(value):
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(Decimal("0.01"))


def build_order_items(order, items_payload):
    subtotal = Decimal("0.00")

    for raw_item in items_payload:
        quantity = int(raw_item.get("quantity", 1))
        price = _to_decimal(raw_item.get("price", 0))
        modifier_total = Decimal("0.00")

        order_item = OrderItem(
            product_id=raw_item.get("product_id"),
            name_snapshot=raw_item["name_snapshot"],
            quantity=quantity,
            price=price,
            notes=raw_item.get("notes"),
            line_total=Decimal("0.00"),
            is_upsell=bool(raw_item.get("is_upsell")),
        )

        for raw_modifier in raw_item.get("modifiers", []):
            modifier_price = _to_decimal(raw_modifier.get("price", 0))
            modifier_total += modifier_price
            order_item.modifiers.append(
                OrderItemModifier(
                    product_modifier_id=raw_modifier.get("product_modifier_id"),
                    name_snapshot=raw_modifier["name_snapshot"],
                    price=modifier_price,
                )
            )

        line_total = (price + modifier_total) * quantity
        order_item.line_total = line_total
        subtotal += line_total
        order.items.append(order_item)

    return subtotal


def append_status_history(order, status, changed_by_type=ChangedByType.USER, changed_by_user_id=None, changed_by_label=None):
    order.status_history.append(
        OrderStatusHistory(
            status=OrderStatus(status) if isinstance(status, str) else status,
            changed_by_type=changed_by_type,
            changed_by_user_id=changed_by_user_id,
            changed_by_label=changed_by_label,
        )
    )


def modifier_label(modifier):
    if modifier.action == "remove":
        return f"Sin {modifier.name}"
    if modifier.action == "add":
        return f"Agregar {modifier.name}"
    return modifier.name


def validate_modifiers(product, raw_modifier_ids):
    """Single check for a line's modifiers (voice cart, voice quote and POS).

    Returns (sorted ids, modifier payloads, modifier total)."""
    try:
        modifier_ids = [int(value) for value in (raw_modifier_ids or [])]
    except (TypeError, ValueError) as exc:
        raise OrderValidationError("Los modificadores son inválidos.") from exc
    if len(modifier_ids) != len(set(modifier_ids)):
        raise OrderValidationError("No repitas el mismo modificador.")
    modifier_map = {
        item.id: item
        for item in product.modifiers
        if item.is_active and item.id in modifier_ids
    }
    if len(modifier_map) != len(modifier_ids):
        raise OrderValidationError(f"Hay modificadores inválidos para {product.name}.")
    required_groups = {
        item.group_name
        for item in product.modifiers
        if item.is_active and item.action == "choice" and item.is_required
    }
    choice_groups = set()
    for item in modifier_map.values():
        if item.action != "choice":
            continue
        if item.group_name in choice_groups:
            raise OrderValidationError(f"Sólo puedes elegir una opción de {item.group_name} para {product.name}.")
        choice_groups.add(item.group_name)
    missing_groups = sorted(required_groups - choice_groups)
    if missing_groups:
        raise OrderValidationError(f"Elige una opción de {', '.join(missing_groups)} para {product.name}.")
    modifiers = [
        {
            "id": item.id,
            "name": modifier_label(item),
            "group": item.group_name,
            "action": item.action,
            "price": f"{_to_decimal(item.price):.2f}",
        }
        for item in sorted(modifier_map.values(), key=lambda row: (row.sort_order, row.id))
    ]
    total = sum((Decimal(item["price"]) for item in modifiers), Decimal("0.00"))
    return [item["id"] for item in modifiers], modifiers, total


def _required_text(payload, field, label):
    value = str(payload.get(field) or "").strip()
    if not value:
        raise OrderValidationError(f"Falta confirmar {label}.")
    return value


def quote_voice_order(*, business, cart, checkout):
    if not cart:
        raise OrderValidationError("El carrito está vacío.")

    try:
        order_type = OrderType(str(checkout.get("order_type")))
        payment_method = PaymentMethod(str(checkout.get("payment_method")))
    except ValueError as exc:
        raise OrderValidationError("Tipo de pedido o método de pago inválido.") from exc

    customer_name = _required_text(checkout, "customer_name", "el nombre del cliente")
    delivery_address = str(checkout.get("delivery_address") or "").strip() or None
    notes = str(checkout.get("notes") or "").strip() or None
    cash_change_for = None
    if (
        order_type == OrderType.DELIVERY
        and payment_method == PaymentMethod.CASH
        and checkout.get("cash_change_for") is not None
    ):
        try:
            cash_change_for = _to_decimal(checkout.get("cash_change_for"))
        except (InvalidOperation, ValueError) as exc:
            raise OrderValidationError("El monto para calcular el cambio no es válido.") from exc
        if cash_change_for <= 0:
            raise OrderValidationError("El monto con el que pagará debe ser mayor que cero.")
    settings = business.settings

    if order_type == OrderType.DELIVERY:
        if settings and not settings.delivery_enabled:
            raise OrderValidationError("El negocio no tiene entregas habilitadas.")
        if not delivery_address:
            raise OrderValidationError("Falta confirmar la dirección de entrega.")

    payment_allowed = {
        PaymentMethod.CASH: not settings or settings.accept_cash,
        PaymentMethod.CARD: not settings or settings.accept_card,
        PaymentMethod.ONLINE: bool(settings and settings.accept_online),
    }
    delivery_methods = getattr(settings, "delivery_payment_methods", None) if settings else None
    if order_type == OrderType.DELIVERY and delivery_methods is not None:
        payment_allowed = {method: method.value in delivery_methods for method in payment_allowed}
    if not payment_allowed[payment_method]:
        raise OrderValidationError("El método de pago elegido no está habilitado.")

    quote_items = []
    subtotal = Decimal("0.00")
    for raw_item in cart:
        try:
            product_id = int(raw_item.get("product_id"))
            quantity = int(raw_item.get("quantity", 1))
            modifier_ids = raw_item.get("modifier_ids", [])
        except (TypeError, ValueError) as exc:
            raise OrderValidationError("Hay un producto, cantidad o modificador inválido.") from exc
        if quantity < 1 or quantity > 99:
            raise OrderValidationError("La cantidad de cada producto debe estar entre 1 y 99.")

        product = Product.query.filter_by(
            id=product_id,
            business_id=business.id,
            is_active=True,
        ).first()
        if not product or product.is_sold_out:
            raise OrderValidationError(f"El producto {product_id} no está disponible.")

        modifier_ids, modifiers, modifier_total = validate_modifiers(product, modifier_ids)
        line_total = (product.price + modifier_total) * quantity
        subtotal += line_total
        quote_items.append(
            {
                "line_id": str(raw_item.get("line_id") or product.id),
                "product_id": product.id,
                "category_id": product.category_id,
                "name": product.name,
                "quantity": quantity,
                "unit_price": f"{product.price:.2f}",
                "modifiers": modifiers,
                "notes": str(raw_item.get("notes") or "").strip() or None,
                "line_total": f"{line_total:.2f}",
                "is_upsell": bool(raw_item.get("is_upsell")),
            }
        )

    shortages = cart_stock_shortages(business.id, quote_items)
    if shortages:
        raise OrderValidationError(
            f"No alcanza el inventario para: {', '.join(shortages)}. Ofrece otra cosa o menos cantidad."
        )

    if order_type == OrderType.DELIVERY and settings and settings.minimum_order_delivery:
        if subtotal < settings.minimum_order_delivery:
            raise OrderValidationError(f"El mínimo para entrega es ${settings.minimum_order_delivery}.")
    if settings and settings.cash_only_threshold and subtotal >= settings.cash_only_threshold:
        if payment_method != PaymentMethod.CASH:
            raise OrderValidationError(
                f"Pedidos desde ${settings.cash_only_threshold} sólo aceptan efectivo."
            )
    if settings and settings.require_prepayment and payment_method == PaymentMethod.CASH:
        raise OrderValidationError("Este negocio requiere un método de pago anticipado.")

    delivery_fee = Decimal("0.00")
    if order_type == OrderType.DELIVERY and settings and settings.delivery_fee:
        delivery_fee = settings.delivery_fee
    if (
        order_type == OrderType.DELIVERY
        and settings
        and settings.free_delivery_threshold
        and subtotal >= settings.free_delivery_threshold
    ):
        delivery_fee = Decimal("0.00")

    promotion, discount = calculate_best_promotion(business, quote_items)
    total = max(Decimal("0.00"), subtotal - discount) + delivery_fee
    change_due = None
    if cash_change_for is not None:
        if cash_change_for < total:
            raise OrderValidationError(f"Para dar cambio, el monto debe ser de al menos ${total:.2f}.")
        change_due = cash_change_for - total

    return {
        "items": quote_items,
        "customer_name": customer_name,
        "order_type": order_type.value,
        "payment_method": payment_method.value,
        "cash_change_for": f"{cash_change_for:.2f}" if cash_change_for is not None else None,
        "change_due": f"{change_due:.2f}" if change_due is not None else None,
        "delivery_address": delivery_address,
        "delivery_address_components": dict(checkout.get("delivery_address_components") or {}),
        "notes": notes,
        "subtotal": f"{subtotal:.2f}",
        "discount": f"{discount:.2f}",
        "promotion_id": promotion.id if promotion else None,
        "promotion_name": promotion.name if promotion else None,
        "delivery_fee": f"{delivery_fee:.2f}",
        "total": f"{total:.2f}",
    }


def submit_voice_order(*, business, call_log, caller_phone, quote):
    existing = Order.query.filter_by(call_log_id=call_log.id).first()
    if existing:
        return existing, True

    order = create_order_from_quote(
        business=business,
        quote=quote,
        phone_number=caller_phone or call_log.phone_number,
        source="voice",
        call_log=call_log,
        changed_by_type=ChangedByType.BOT,
        changed_by_label="Gemini Live",
        ai_call_summary="Pedido confirmado por Gemini Live durante la llamada.",
        transcript_preview=(call_log.transcript or "")[-2000:] or None,
    )
    call_log.resulted_in_order = True
    return order, False


def create_order_from_quote(
    *,
    business,
    quote,
    phone_number,
    source,
    call_log=None,
    changed_by_type=ChangedByType.USER,
    changed_by_user_id=None,
    changed_by_label=None,
    ai_call_summary=None,
    transcript_preview=None,
):
    order = Order(
        business_id=business.id,
        call_log_id=call_log.id if call_log else None,
        folio=generate_folio(),
        customer_name=quote["customer_name"],
        phone_number=phone_number,
        type=OrderType(quote["order_type"]),
        status=OrderStatus.NEW,
        subtotal=_to_decimal(quote["subtotal"]),
        discount=_to_decimal(quote.get("discount")),
        promotion_id=quote.get("promotion_id"),
        promotion_name_snapshot=quote.get("promotion_name"),
        delivery_fee=_to_decimal(quote["delivery_fee"]),
        total=_to_decimal(quote["total"]),
        delivery_address=quote.get("delivery_address"),
        **(quote.get("delivery_address_components") or {}),
        notes=quote.get("notes"),
        payment_method=PaymentMethod(quote["payment_method"]),
        cash_change_for=_to_decimal(quote.get("cash_change_for")) if quote.get("cash_change_for") is not None else None,
        ai_call_summary=ai_call_summary,
        transcript_preview=transcript_preview,
        source=source,
        estimated_minutes=estimate_ready_minutes(business)["minutes"],
    )
    if phone_number != "MOSTRADOR":
        order.customer = get_or_create_customer(
            business_id=business.id,
            phone_number=order.phone_number,
            name=order.customer_name,
        )
    build_order_items(
        order,
        [
            {
                "product_id": item["product_id"],
                "name_snapshot": item["name"],
                "quantity": item["quantity"],
                "price": item["unit_price"],
                "notes": item.get("notes"),
                "is_upsell": bool(item.get("is_upsell")),
                "modifiers": [
                    {
                        "product_modifier_id": modifier["id"],
                        "name_snapshot": modifier["name"],
                        "price": modifier["price"],
                    }
                    for modifier in item.get("modifiers", [])
                ],
            }
            for item in quote["items"]
        ],
    )
    append_status_history(
        order,
        OrderStatus.NEW,
        changed_by_type=changed_by_type,
        changed_by_user_id=changed_by_user_id,
        changed_by_label=changed_by_label,
    )
    db.session.add(order)
    db.session.flush()
    if order.customer:
        order.customer.last_order_at = order.created_at
    return order


# Kitchen load: each order still being made adds this much to the wait.
# shortcut: fixed for every business; make it a setting if owners ask to tune it.
MINUTES_PER_OPEN_ORDER = 3
OPEN_KITCHEN_STATUSES = (OrderStatus.NEW, OrderStatus.CONFIRMED, OrderStatus.PREPARING)
UPSELL_LOOKBACK_WEEKS = 8


def _business_zone(business):
    settings = getattr(business, "settings", None)
    try:
        return ZoneInfo(getattr(settings, "timezone", None) or "America/Tijuana")
    except Exception:
        return ZoneInfo("America/Tijuana")


def _local_day_start_utc(business, now):
    zone = _business_zone(business)
    local_day = now.astimezone(zone).date()
    return datetime.combine(local_day, time.min, tzinfo=zone).astimezone(timezone.utc)


def _aware(value):
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def busy_status(settings, now=None):
    """Extra minutes while the owner marked the kitchen as saturated, else 0."""
    now = now or datetime.now(timezone.utc)
    until = _aware(getattr(settings, "busy_until", None)) if settings else None
    if not until or until <= now:
        return {"busy": False, "extra_minutes": 0, "until": None}
    return {"busy": True, "extra_minutes": int(settings.busy_extra_minutes or 0), "until": until.isoformat()}


def estimate_ready_minutes(business, now=None, open_orders=None):
    """prep time + open orders today x MINUTES_PER_OPEN_ORDER (+ busy extra). None when prep time is not set."""
    now = now or datetime.now(timezone.utc)
    settings = getattr(business, "settings", None)
    busy = busy_status(settings, now)
    prep = getattr(settings, "estimated_prep_time_minutes", None) if settings else None
    if open_orders is None:
        open_orders = Order.query.filter(
            Order.business_id == business.id,
            Order.status.in_(OPEN_KITCHEN_STATUSES),
            Order.created_at >= _local_day_start_utc(business, now),
        ).count()
    minutes = None
    if prep:
        minutes = int(prep) + open_orders * MINUTES_PER_OPEN_ORDER + busy["extra_minutes"]
    return {"minutes": minutes, "open_orders": open_orders, **busy}


def suggest_upsell(business, product_ids, now=None):
    """The product most often ordered together with the cart's products in the last 8 weeks."""
    product_ids = {int(item) for item in product_ids if item}
    if not product_ids:
        return None
    now = now or datetime.now(timezone.utc)
    other = db.aliased(OrderItem)
    rows = (
        db.session.query(other.product_id, func.count(func.distinct(other.order_id)).label("times"))
        .join(OrderItem, OrderItem.order_id == other.order_id)
        .join(Order, Order.id == other.order_id)
        .filter(
            Order.business_id == business.id,
            Order.status != OrderStatus.CANCELLED,
            Order.created_at >= now - timedelta(weeks=UPSELL_LOOKBACK_WEEKS),
            OrderItem.product_id.in_(product_ids),
            other.product_id.isnot(None),
            other.product_id.notin_(product_ids),
        )
        .group_by(other.product_id)
        .order_by(func.count(func.distinct(other.order_id)).desc(), other.product_id)
        .limit(5)
        .all()
    )
    for product_id, times in rows:
        product = Product.query.filter_by(id=product_id, business_id=business.id, is_active=True, is_sold_out=False).first()
        if product and not cart_stock_shortages(business.id, [{"product_id": product.id, "quantity": 1}]):
            return {"id": product.id, "name": product.name, "price": f"{_to_decimal(product.price):.2f}", "times": times}
    return None


ORDER_STATUS_LABELS = {
    OrderStatus.NEW: "recibido, aún no lo empiezan",
    OrderStatus.CONFIRMED: "confirmado por el negocio",
    OrderStatus.PREPARING: "en preparación",
    OrderStatus.READY: "listo",
    OrderStatus.OUT_FOR_DELIVERY: "en camino",
    OrderStatus.DELIVERED: "entregado",
    OrderStatus.CANCELLED: "cancelado",
}


def caller_order_status(business, phone_number, now=None):
    """Latest order of today from this phone, for '¿ya viene mi pedido?'."""
    from app.utils.phone import normalize_phone_number

    now = now or datetime.now(timezone.utc)
    phones = {value for value in (phone_number, normalize_phone_number(phone_number)) if value}
    if not phones:
        return None
    order = (
        Order.query.filter(
            Order.business_id == business.id,
            Order.phone_number.in_(phones),
            Order.created_at >= _local_day_start_utc(business, now),
        )
        .order_by(Order.created_at.desc(), Order.id.desc())
        .first()
    )
    if not order:
        return None
    result = {
        "folio": order.folio,
        "status": order.status.value,
        "status_label": ORDER_STATUS_LABELS[order.status],
        "order_type": order.type.value,
        "total": f"{_to_decimal(order.total):.2f}",
        "items": [f"{item.quantity} {item.name_snapshot}" for item in order.items],
    }
    if order.status in OPEN_KITCHEN_STATUSES and order.estimated_minutes:
        elapsed = (now - _aware(order.created_at)).total_seconds() / 60
        result["ready_in_minutes"] = max(0, round(order.estimated_minutes - elapsed))
    return result
