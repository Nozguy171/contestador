"""Gemini in plain text/JSON mode (not Live): menu import from a photo or PDF, and why a call ended without an order."""

import json
import threading
from decimal import Decimal, InvalidOperation

from flask import current_app

from app.extensions import db

MENU_PROMPT = """Lee este menú de restaurante y devuelve SOLO JSON con esta forma:
{"categories":[{"name":"Tacos","products":[{"name":"Taco de pastor","description":"","price":25,
"modifiers":[{"group":"Tortilla","name":"Harina","price":5}]}]}]}
Precios en pesos como número, sin signo. Si un producto tiene varios tamaños con precio, usa el menor como price
y cada tamaño como modificador del grupo "Tamaño" con la diferencia de precio. No inventes productos."""

NO_ORDER_REASONS = {
    "hung_up": "Pidió y colgó",
    "out_of_zone": "Fuera de zona",
    "wanted_human": "Quería hablar con una persona",
    "info_only": "Solo pidió información",
    "not_understood": "El bot no entendió",
    "missing_product": "Pidió algo que no hay",
    "other": "Otro",
}

NO_ORDER_PROMPT = """Esta es la transcripción de una llamada a un restaurante que terminó sin pedido.
Clasifica el motivo principal con una de estas claves: {keys}.
Responde SOLO JSON: {{"reason":"<clave>","confidence":<0 a 1>,"note":"<máximo 15 palabras>"}}

Transcripción:
{transcript}"""


def _client():
    from google import genai

    return genai.Client(api_key=current_app.config["GEMINI_API_KEY"])


def generate_json(contents) -> dict:
    """One JSON response from the text model. Raises on any provider or parse error."""
    from google.genai import types

    response = _client().models.generate_content(
        model=current_app.config["GEMINI_TEXT_MODEL"],
        contents=contents,
        config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
    )
    text = (response.text or "").strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    return json.loads(text)


# --- Menu import ----------------------------------------------------------------


def _price(value) -> float:
    try:
        number = Decimal(str(value).replace("$", "").replace(",", "").strip() or "0")
    except InvalidOperation:
        return 0.0
    return float(max(number, Decimal(0)).quantize(Decimal("0.01")))


def _text(value, limit) -> str:
    return " ".join(str(value or "").split())[:limit]


def normalize_menu(raw) -> dict:
    """Keep only well-formed names/prices; whatever Gemini returns, the preview gets a predictable shape."""
    categories = []
    for category in (raw or {}).get("categories") or []:
        if not isinstance(category, dict):
            continue
        name = _text(category.get("name"), 160) or "General"
        products = []
        for product in category.get("products") or []:
            if not isinstance(product, dict) or not _text(product.get("name"), 160):
                continue
            modifiers = [
                {
                    "group": _text(item.get("group"), 120) or "Opciones",
                    "name": _text(item.get("name"), 160),
                    "price": _price(item.get("price")),
                }
                for item in product.get("modifiers") or []
                if isinstance(item, dict) and _text(item.get("name"), 160)
            ]
            products.append(
                {
                    "name": _text(product.get("name"), 160),
                    "description": _text(product.get("description"), 500),
                    "price": _price(product.get("price")),
                    "modifiers": modifiers,
                }
            )
        if products:
            categories.append({"name": name, "products": products})
    return {"categories": categories}


def extract_menu(data: bytes, mime_type: str) -> dict:
    from google.genai import types

    return normalize_menu(generate_json([types.Part.from_bytes(data=data, mime_type=mime_type), MENU_PROMPT]))


def create_menu(business, menu: dict) -> dict:
    """Create categories, products and modifiers in one transaction. Existing categories are reused by name."""
    from app.models import Category, Product, ProductModifier

    menu = normalize_menu(menu)
    existing = {category.name.casefold(): category for category in business.categories}
    created = {"categories": 0, "products": 0}
    try:
        for order, item in enumerate(menu["categories"]):
            category = existing.get(item["name"].casefold())
            if not category:
                category = Category(business_id=business.id, name=item["name"], sort_order=order)
                db.session.add(category)
                db.session.flush()
                existing[item["name"].casefold()] = category
                created["categories"] += 1
            for raw in item["products"]:
                product = Product(
                    business_id=business.id,
                    category_id=category.id,
                    name=raw["name"],
                    description=raw["description"] or None,
                    price=Decimal(str(raw["price"])),
                )
                for position, modifier in enumerate(raw["modifiers"]):
                    product.modifiers.append(
                        ProductModifier(name=modifier["name"], group_name=modifier["group"], price=Decimal(str(modifier["price"])), sort_order=position)
                    )
                db.session.add(product)
                created["products"] += 1
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return created


# --- Why there was no order -------------------------------------------------------


def classify_no_order(call_id: int) -> None:
    from app.models import CallLog

    call = db.session.get(CallLog, call_id)
    if not call or call.resulted_in_order or not (call.transcript or "").strip():
        return
    result = generate_json(
        NO_ORDER_PROMPT.format(keys=", ".join(NO_ORDER_REASONS), transcript=call.transcript[-6000:])
    )
    reason = result.get("reason") if result.get("reason") in NO_ORDER_REASONS else "other"
    try:
        confidence = min(max(float(result.get("confidence", 0)), 0.0), 1.0)
    except (TypeError, ValueError):
        confidence = 0.0
    note = _text(result.get("note"), 200)
    db.session.refresh(call)
    if call.resulted_in_order:
        return
    call.ai_summary = f"Sin pedido: {NO_ORDER_REASONS[reason]}." + (f" {note}" if note else "")
    call.confidence = round(confidence, 2)
    db.session.commit()


def _run_classification(app, call_id: int) -> None:
    with app.app_context():
        try:
            classify_no_order(call_id)
        except Exception:
            db.session.rollback()
            app.logger.warning("No-order classification failed for call %s", call_id, exc_info=True)
        finally:
            db.session.remove()


def schedule_no_order_classification(app, call_id) -> None:
    """Fire and forget. Never raises, never blocks the call that just ended."""
    try:
        if not call_id or not app.config.get("GEMINI_API_KEY"):
            return
        threading.Thread(target=_run_classification, args=(app, call_id), daemon=True).start()
    except Exception:
        app.logger.warning("Could not schedule no-order classification", exc_info=True)
