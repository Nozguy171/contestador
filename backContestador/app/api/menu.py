from decimal import Decimal, InvalidOperation
import unicodedata

from flask import Blueprint, current_app, g, request
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    Category,
    InventoryItem,
    MenuRule,
    Product,
    ProductIngredient,
    ProductModifier,
)
from app.models.enums import MenuRuleType
from app.utils import rate_limit
from app.utils.auth import require_business
from app.utils.responses import error, success

bp = Blueprint("menu", __name__, url_prefix="/api/v1/menu")


def _parse_price(value):
    try:
        price = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return price if price >= 0 else None


def _normalize_modifiers(raw_modifiers):
    if not isinstance(raw_modifiers, list):
        return None
    normalized = []
    for raw_modifier in raw_modifiers:
        if not isinstance(raw_modifier, dict):
            return None
        name = str(raw_modifier.get("name") or "").strip()
        group_name = str(raw_modifier.get("group_name") or "Personalización").strip()
        action = str(raw_modifier.get("action") or "choice").strip().lower()
        price = _parse_price(raw_modifier.get("price", 0))
        try:
            sort_order = int(raw_modifier.get("sort_order", 0))
        except (TypeError, ValueError):
            return None
        if not name or not group_name or action not in {"choice", "add", "remove"} or price is None:
            return None
        if action == "remove" and price != 0:
            return None
        normalized.append(
            {
                "name": name,
                "group_name": group_name,
                "action": action,
                "price": price,
                "is_active": bool(raw_modifier.get("is_active", True)),
                "sort_order": sort_order,
                "is_required": bool(raw_modifier.get("is_required", False)) if action == "choice" else False,
            }
        )
    return normalized


def _normalize_aliases(raw_aliases, canonical_name):
    if raw_aliases in (None, ""):
        return []
    if not isinstance(raw_aliases, list):
        return None
    if len(raw_aliases) > 12:
        return None
    canonical = _alias_key(canonical_name)
    normalized = []
    seen = {canonical}
    for raw in raw_aliases:
        alias = " ".join(str(raw or "").split()).strip()
        if len(alias) > 80:
            return None
        key = _alias_key(alias)
        if not alias or not key or key in seen:
            continue
        seen.add(key)
        normalized.append(alias)
    return normalized


def _alias_key(value):
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join("".join(char if char.isalnum() else " " for char in text).split())


def _normalize_ingredients(raw_ingredients):
    if not isinstance(raw_ingredients, list):
        return None
    normalized = []
    seen = set()
    for raw_ingredient in raw_ingredients:
        if not isinstance(raw_ingredient, dict):
            return None
        try:
            inventory_item_id = int(raw_ingredient.get("inventory_item_id"))
            quantity = Decimal(str(raw_ingredient.get("quantity")))
        except (InvalidOperation, TypeError, ValueError):
            return None
        if quantity <= 0 or inventory_item_id in seen:
            return None
        inventory_item = InventoryItem.query.filter_by(
            id=inventory_item_id,
            business_id=g.current_business.id,
        ).first()
        if not inventory_item:
            return None
        seen.add(inventory_item_id)
        normalized.append(
            {
                "inventory_item_id": inventory_item_id,
                "quantity": quantity,
            }
        )
    return normalized


def _serialize_product(item):
    row = item.to_dict()
    row["modifiers"] = [modifier.to_dict() for modifier in item.modifiers]
    row["ingredients"] = [
        {
            **ingredient.to_dict(),
            "inventory_item_name": ingredient.inventory_item.name,
            "unit": ingredient.inventory_item.unit,
        }
        for ingredient in item.ingredients
    ]
    return row


def _image_url(value):
    url = str(value or "").strip()
    if not url:
        return None
    if len(url) > 2048 or not (
        url.startswith("https://")
        or url.startswith("http://")
        or url.startswith("/api/v1/uploads/")
    ):
        raise ValueError("La imagen debe ser una URL válida o un archivo subido.")
    return url


def _category_belongs_to_business(category_id):
    if category_id in (None, ""):
        return True
    try:
        return Category.query.filter_by(id=int(category_id), business_id=g.current_business.id).first() is not None
    except (TypeError, ValueError):
        return False


def _availability_is_valid(is_active, is_sold_out):
    return not (bool(is_active) and bool(is_sold_out))


@bp.get("/categories")
@require_business()
def list_categories():
    items = Category.query.filter_by(business_id=g.current_business.id).order_by(Category.sort_order.asc(), Category.id.asc()).all()
    payload = []
    for item in items:
        row = item.to_dict()
        row["product_count"] = Product.query.filter_by(category_id=item.id).count()
        payload.append(row)
    return success(payload)


@bp.post("/categories")
@require_business("manager")
def create_category():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return error("El nombre de la categoría es obligatorio.", 400)
    item = Category(
        business_id=g.current_business.id,
        name=name,
        description=data.get("description"),
        sort_order=int(data.get("sort_order", 0)),
        is_active=bool(data.get("is_active", True)),
    )
    db.session.add(item)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return error("Ya existe una categoría con ese nombre.", 409)
    return success(item.to_dict(), "Categoría creada.", 201)


@bp.put("/categories/<int:category_id>")
@require_business("manager")
def update_category(category_id):
    item = Category.query.filter_by(id=category_id, business_id=g.current_business.id).first()
    if not item:
        return error("Categoría no encontrada.", 404)
    data = request.get_json(silent=True) or {}
    for field in ["name", "description", "sort_order", "is_active"]:
        if field in data:
            setattr(item, field, data[field])
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return error("Ya existe una categoría con ese nombre.", 409)
    return success(item.to_dict(), "Categoría actualizada.")


@bp.delete("/categories/<int:category_id>")
@require_business("manager")
def delete_category(category_id):
    item = Category.query.filter_by(id=category_id, business_id=g.current_business.id).first()
    if not item:
        return error("Categoría no encontrada.", 404)
    db.session.delete(item)
    db.session.commit()
    return success(message="Categoría eliminada.")


@bp.get("/products")
@require_business()
def list_products():
    query = Product.query.filter_by(business_id=g.current_business.id)
    category_id = request.args.get("category_id", type=int)
    include_inactive = request.args.get("include_inactive", "false").lower() == "true"

    if category_id is not None:
        query = query.filter_by(category_id=category_id)
    if not include_inactive:
        query = query.filter_by(is_active=True)

    items = query.order_by(Product.id.desc()).all()
    payload = []
    for item in items:
        payload.append(_serialize_product(item))
    return success(payload)


@bp.post("/products")
@require_business("manager")
def create_product():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    price = _parse_price(data.get("price"))
    if not name or price is None:
        return error("El nombre y un precio mayor o igual a cero son obligatorios.", 400)
    if not _category_belongs_to_business(data.get("category_id")):
        return error("La categoría seleccionada no pertenece a este negocio.", 400)
    modifiers = _normalize_modifiers(data.get("modifiers", []))
    if modifiers is None:
        return error("Revisa el nombre, grupo, acción y precio de las personalizaciones.", 400)
    aliases = _normalize_aliases(data.get("aliases", []), name)
    if aliases is None:
        return error("Los alias deben ser una lista de hasta 12 nombres cortos.", 400)
    ingredients = _normalize_ingredients(data.get("ingredients", []))
    if ingredients is None:
        return error("La receta contiene ingredientes o cantidades inválidas.", 400)
    try:
        image_url = _image_url(data.get("image_url"))
    except ValueError as exc:
        return error(str(exc), 400)

    item = Product(
        business_id=g.current_business.id,
        category_id=data.get("category_id"),
        name=name,
        description=data.get("description"),
        aliases=aliases,
        price=price,
        image_url=image_url,
        is_active=bool(data.get("is_active", True)),
        is_sold_out=bool(data.get("is_sold_out", False)),
    )
    if not _availability_is_valid(item.is_active, item.is_sold_out):
        return error("Un producto no puede estar disponible y agotado al mismo tiempo.", 400)
    db.session.add(item)
    db.session.flush()

    for raw_modifier in modifiers:
        item.modifiers.append(
            ProductModifier(
                name=raw_modifier["name"],
                group_name=raw_modifier["group_name"],
                action=raw_modifier["action"],
                price=raw_modifier.get("price", 0),
                is_active=raw_modifier.get("is_active", True),
                sort_order=raw_modifier.get("sort_order", 0),
                is_required=raw_modifier.get("is_required", False),
            )
        )

    for raw_ingredient in ingredients:
        item.ingredients.append(ProductIngredient(**raw_ingredient))

    db.session.commit()
    return success(_serialize_product(item), "Producto creado.", 201)


@bp.put("/products/<int:product_id>")
@require_business("manager")
def update_product(product_id):
    item = Product.query.filter_by(id=product_id, business_id=g.current_business.id).first()
    if not item:
        return error("Producto no encontrado.", 404)

    data = request.get_json(silent=True) or {}
    if "name" in data and not str(data.get("name") or "").strip():
        return error("El nombre del producto no puede quedar vacío.", 400)
    if "price" in data:
        price = _parse_price(data["price"])
        if price is None:
            return error("El precio debe ser mayor o igual a cero.", 400)
        data["price"] = price
    if "category_id" in data and not _category_belongs_to_business(data["category_id"]):
        return error("La categoría seleccionada no pertenece a este negocio.", 400)
    modifiers = None
    if "modifiers" in data:
        modifiers = _normalize_modifiers(data["modifiers"])
        if modifiers is None:
            return error("Revisa el nombre, grupo, acción y precio de las personalizaciones.", 400)
    if "aliases" in data:
        aliases = _normalize_aliases(data["aliases"], data.get("name", item.name))
        if aliases is None:
            return error("Los alias deben ser una lista de hasta 12 nombres cortos.", 400)
        data["aliases"] = aliases
    ingredients = None
    if "ingredients" in data:
        ingredients = _normalize_ingredients(data["ingredients"])
        if ingredients is None:
            return error("La receta contiene ingredientes o cantidades inválidas.", 400)
    if "image_url" in data:
        try:
            data["image_url"] = _image_url(data.get("image_url"))
        except ValueError as exc:
            return error(str(exc), 400)
    availability_before = (item.is_active, item.is_sold_out)
    for field in ["category_id", "name", "description", "price", "image_url", "is_active", "is_sold_out", "aliases"]:
        if field in data:
            setattr(item, field, data[field])
    if (item.is_active, item.is_sold_out) != availability_before:
        # The owner decided by hand: restocking must not override it.
        item.auto_sold_out = False

    if not _availability_is_valid(item.is_active, item.is_sold_out):
        return error("Un producto no puede estar disponible y agotado al mismo tiempo.", 400)

    if "modifiers" in data:
        ProductModifier.query.filter_by(product_id=item.id).delete()
        for raw_modifier in modifiers or []:
            db.session.add(
                ProductModifier(
                    product_id=item.id,
                    name=raw_modifier["name"],
                    group_name=raw_modifier["group_name"],
                    action=raw_modifier["action"],
                    price=raw_modifier.get("price", 0),
                    is_active=raw_modifier.get("is_active", True),
                    sort_order=raw_modifier.get("sort_order", 0),
                    is_required=raw_modifier.get("is_required", False),
                )
            )

    if "ingredients" in data:
        ProductIngredient.query.filter_by(product_id=item.id).delete()
        for raw_ingredient in ingredients or []:
            db.session.add(ProductIngredient(product_id=item.id, **raw_ingredient))

    db.session.commit()
    return success(_serialize_product(item), "Producto actualizado.")


@bp.post("/products/<int:product_id>/aliases")
@require_business("manager")
def teach_product_alias(product_id):
    """"Enséñale al bot": a phrase the bot did not understand becomes an alias of the product."""
    item = Product.query.filter_by(id=product_id, business_id=g.current_business.id).first()
    if not item:
        return error("Producto no encontrado.", 404)
    phrase = " ".join(str((request.get_json(silent=True) or {}).get("phrase") or "").split())
    key = _alias_key(phrase)
    if not key:
        return error("Escribe la frase que dijo el cliente.", 400)
    if len(phrase) > 80:
        return error("La frase es muy larga; usa hasta 80 letras.", 400)
    if key in {_alias_key(item.name), *(_alias_key(alias) for alias in item.aliases or [])}:
        return success(_serialize_product(item), "El bot ya reconoce esa frase.")
    for other in Product.query.filter(Product.business_id == g.current_business.id, Product.id != item.id).all():
        if key in {_alias_key(other.name), *(_alias_key(alias) for alias in other.aliases or [])}:
            return error(f"Esa frase ya es de {other.name}.", 409)
    if len(item.aliases or []) >= 12:
        return error("Este producto ya tiene 12 alias; quita uno antes.", 400)
    item.aliases = [*(item.aliases or []), phrase]
    db.session.commit()
    return success(_serialize_product(item), "Listo, el bot ya lo entiende.", 201)


@bp.delete("/products/<int:product_id>")
@require_business("manager")
def delete_product(product_id):
    item = Product.query.filter_by(id=product_id, business_id=g.current_business.id).first()
    if not item:
        return error("Producto no encontrado.", 404)
    db.session.delete(item)
    db.session.commit()
    return success(message="Producto eliminado.")


@bp.get("/rules")
@require_business()
def list_rules():
    items = MenuRule.query.filter_by(business_id=g.current_business.id).order_by(MenuRule.id.desc()).all()
    return success([item.to_dict() for item in items])


@bp.post("/rules")
@require_business("manager")
def create_rule():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    rule_type = data.get("type")
    if not name or not rule_type:
        return error("name and type are required", 400)

    item = MenuRule(
        business_id=g.current_business.id,
        name=name,
        type=MenuRuleType(rule_type),
        description=data.get("description"),
        is_active=bool(data.get("is_active", True)),
        config=data.get("config", {}),
    )
    db.session.add(item)
    db.session.commit()
    return success(item.to_dict(), "Rule created", 201)


@bp.put("/rules/<int:rule_id>")
@require_business("manager")
def update_rule(rule_id):
    item = MenuRule.query.filter_by(id=rule_id, business_id=g.current_business.id).first()
    if not item:
        return error("Rule not found", 404)
    data = request.get_json(silent=True) or {}
    for field in ["name", "type", "description", "is_active", "config"]:
        if field in data:
            value = data[field]
            if field == "type":
                value = MenuRuleType(value)
            setattr(item, field, value)
    db.session.commit()
    return success(item.to_dict(), "Rule updated")


@bp.delete("/rules/<int:rule_id>")
@require_business("manager")
def delete_rule(rule_id):
    item = MenuRule.query.filter_by(id=rule_id, business_id=g.current_business.id).first()
    if not item:
        return error("Rule not found", 404)
    db.session.delete(item)
    db.session.commit()
    return success(message="Rule deleted")


# --- Importar el menú desde fotos o PDF (el dueño, sin ayuda) ------------------------

MENU_IMPORTS_PER_DAY = 15  # cada lectura es una llamada a Gemini que pagamos nosotros


@bp.post("/import")
@require_business("manager")
def preview_import():
    from app.services.gemini_text import extract_menu, mark_existing, read_menu_uploads

    business = g.current_business
    if rate_limit.is_limited("menu_import", str(business.id), window_seconds=86400, max_hits=MENU_IMPORTS_PER_DAY):
        return error("Ya leíste muchos menús hoy. Intenta mañana o agrega los productos a mano.", 429)
    files, problem = read_menu_uploads(request.files.getlist("files"))
    if problem:
        return error(problem, 400)
    rate_limit.hit("menu_import", str(business.id), window_seconds=86400, max_hits=MENU_IMPORTS_PER_DAY)
    try:
        menu = extract_menu(files)
    except Exception as exc:
        current_app.logger.warning("Menu import failed business=%s: %s", business.id, exc)
        return error("No pudimos leer el menú. Prueba con fotos más claras.", 502)
    return success(mark_existing(business, menu))


@bp.post("/import/apply")
@require_business("manager")
def apply_import():
    from app.services.gemini_text import create_menu

    created = create_menu(g.current_business, request.get_json(silent=True) or {})
    return success(created, "Menú creado", 201)
