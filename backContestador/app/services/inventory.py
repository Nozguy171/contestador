from collections import defaultdict
from decimal import Decimal

from app.extensions import db
from app.models import InventoryItem, InventoryMovement, Order, OrderItem, Product, ProductIngredient
from app.models.enums import OrderStatus


class InventoryStockError(ValueError):
    pass


def _order_requirements(order):
    requirements = defaultdict(lambda: Decimal("0"))
    for order_item in order.items:
        if not order_item.product_id:
            continue
        product = db.session.get(Product, order_item.product_id)
        if not product:
            continue
        for ingredient in product.ingredients:
            requirements[ingredient.inventory_item_id] += (
                ingredient.quantity * order_item.quantity
            )
    return requirements


def consume_order_inventory(order, *, changed_by_user_id=None, changed_by_label=None):
    existing = InventoryMovement.query.filter_by(
        business_id=order.business_id,
        order_id=order.id,
        movement_type="sale",
    ).first()
    if existing:
        return

    requirements = _order_requirements(order)
    if not requirements:
        return
    items = {
        item.id: item
        for item in InventoryItem.query.filter(
            InventoryItem.business_id == order.business_id,
            InventoryItem.id.in_(requirements),
        ).with_for_update().all()
    }
    shortages = []
    for item_id, required in requirements.items():
        item = items.get(item_id)
        if not item or item.quantity < required:
            available = item.quantity if item else Decimal("0")
            name = item.name if item else f"Ingrediente {item_id}"
            unit = item.unit if item else ""
            shortages.append(f"{name}: faltan {required - available:g} {unit}".strip())
    if shortages:
        raise InventoryStockError(
            "No se puede confirmar por inventario insuficiente: " + ", ".join(shortages)
        )

    for item_id, required in requirements.items():
        item = items[item_id]
        item.quantity -= required
        db.session.add(
            InventoryMovement(
                business_id=order.business_id,
                inventory_item_id=item.id,
                order_id=order.id,
                movement_type="sale",
                quantity_delta=-required,
                quantity_after=item.quantity,
                reason=f"Consumo por pedido {order.folio}",
                changed_by_user_id=changed_by_user_id,
                changed_by_label=changed_by_label,
            )
        )
    refresh_auto_sold_out(order.business_id, list(requirements))


def reverse_order_inventory(order, *, changed_by_user_id=None, changed_by_label=None):
    sales = InventoryMovement.query.filter_by(
        business_id=order.business_id,
        order_id=order.id,
        movement_type="sale",
    ).all()
    if not sales:
        return
    reversed_item_ids = {
        movement.inventory_item_id
        for movement in InventoryMovement.query.filter_by(
            business_id=order.business_id,
            order_id=order.id,
            movement_type="reversal",
        ).all()
    }
    item_ids = [movement.inventory_item_id for movement in sales if movement.inventory_item_id not in reversed_item_ids]
    if not item_ids:
        return
    items = {
        item.id: item
        for item in InventoryItem.query.filter(InventoryItem.id.in_(item_ids)).with_for_update().all()
    }
    for sale in sales:
        if sale.inventory_item_id in reversed_item_ids:
            continue
        item = items.get(sale.inventory_item_id)
        if not item:
            continue
        restored = -sale.quantity_delta
        item.quantity += restored
        db.session.add(
            InventoryMovement(
                business_id=order.business_id,
                inventory_item_id=item.id,
                order_id=order.id,
                movement_type="reversal",
                quantity_delta=restored,
                quantity_after=item.quantity,
                reason=f"Devolución por cancelación de {order.folio}",
                changed_by_user_id=changed_by_user_id,
                changed_by_label=changed_by_label,
            )
        )
    refresh_auto_sold_out(order.business_id, list(items))


def apply_order_inventory_transition(
    order,
    new_status,
    *,
    changed_by_user_id=None,
    changed_by_label=None,
):
    if new_status == "cancelled":
        reverse_order_inventory(
            order,
            changed_by_user_id=changed_by_user_id,
            changed_by_label=changed_by_label,
        )
    elif new_status not in {"new"}:
        consume_order_inventory(
            order,
            changed_by_user_id=changed_by_user_id,
            changed_by_label=changed_by_label,
        )


def _requirements_for_lines(lines):
    """{inventory_item_id: quantity} needed for [{product_id, quantity}] lines with a recipe."""
    quantities = defaultdict(int)
    for line in lines:
        if line.get("product_id"):
            quantities[int(line["product_id"])] += int(line.get("quantity") or 1)
    requirements = defaultdict(lambda: Decimal("0"))
    names = {}
    if not quantities:
        return requirements, names
    ingredients = ProductIngredient.query.filter(ProductIngredient.product_id.in_(quantities)).all()
    for ingredient in ingredients:
        requirements[ingredient.inventory_item_id] += ingredient.quantity * quantities[ingredient.product_id]
        names.setdefault(ingredient.inventory_item_id, set()).add(ingredient.product_id)
    return requirements, names


def cart_stock_shortages(business_id, lines):
    """Names of cart products whose recipe does not fit the stock left after today's unconfirmed orders.

    Stock is only consumed when the kitchen confirms, so orders still NEW are reserved here."""
    requirements, products_by_item = _requirements_for_lines(lines)
    if not requirements:
        return []
    reserved_lines = [
        {"product_id": product_id, "quantity": quantity}
        for product_id, quantity in db.session.query(OrderItem.product_id, OrderItem.quantity)
        .join(Order, Order.id == OrderItem.order_id)
        .filter(
            Order.business_id == business_id,
            Order.status == OrderStatus.NEW,
            OrderItem.product_id.isnot(None),
        )
        .all()
    ]
    reserved, _ = _requirements_for_lines(reserved_lines)
    stock = {
        item.id: item
        for item in InventoryItem.query.filter(
            InventoryItem.business_id == business_id,
            InventoryItem.id.in_(requirements),
        ).all()
    }
    short_products = set()
    for item_id, required in requirements.items():
        item = stock.get(item_id)
        available = (item.quantity if item and item.is_active else Decimal("0")) - reserved.get(item_id, Decimal("0"))
        if available < required:
            short_products |= products_by_item[item_id]
    if not short_products:
        return []
    return sorted(product.name for product in Product.query.filter(Product.id.in_(short_products)).all())


def refresh_auto_sold_out(business_id, inventory_item_ids):
    """Sell out recipe products that no longer fit one portion; bring back the ones the system sold out."""
    if not inventory_item_ids:
        return
    products = (
        Product.query.join(ProductIngredient, ProductIngredient.product_id == Product.id)
        .filter(Product.business_id == business_id, ProductIngredient.inventory_item_id.in_(inventory_item_ids))
        .distinct()
        .all()
    )
    for product in products:
        fits = all(
            ingredient.inventory_item.is_active and ingredient.inventory_item.quantity >= ingredient.quantity
            for ingredient in product.ingredients
        )
        if not fits and product.is_active:
            product.is_active, product.is_sold_out, product.auto_sold_out = False, True, True
        elif fits and product.auto_sold_out:
            product.is_active, product.is_sold_out, product.auto_sold_out = True, False, False
