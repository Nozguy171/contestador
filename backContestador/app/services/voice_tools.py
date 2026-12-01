from __future__ import annotations

import secrets
import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any
from uuid import uuid4

from sqlalchemy import or_

from app.extensions import db
from app.models import CallLogToolCall, Category, GeoSettlement, GeoStreet, Product
from app.services.address_catalog import delivery_coverage_status, normalize_address_name, resolve_geo_address
from app.services.orders import (
    OrderValidationError,
    caller_order_status,
    estimate_ready_minutes,
    modifier_label,
    quote_voice_order,
    submit_voice_order,
    suggest_upsell,
    validate_modifiers,
)
from app.utils.phone import normalize_phone_number


# Kept terse: every declaration is re-read and billed as input on each turn of the call.
VOICE_FUNCTION_DECLARATIONS: list[dict[str, Any]] = [
    {"name": "list_menu_categories", "description": "Categorías del menú.", "parameters": {"type": "object", "properties": {}}},
    {
        "name": "search_menu",
        "description": "Busca productos (query vacío = todo). Trae precio, includes {nombre: id para quitar} y options.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "category_id": {"type": "integer"}, "page": {"type": "integer"}},
            "required": ["query"],
        },
    },
    {
        "name": "resolve_menu_item",
        "description": "Candidatos para un nombre de producto dudoso.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "cart",
        "description": "add suma qty del producto id; update fija qty/opciones/notes de line_id; remove quita line_id; view lo muestra.",
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "update", "remove", "view"]},
                "id": {"type": "integer"},
                "line_id": {"type": "string"},
                "qty": {"type": "integer"},
                "modifiers": {"type": "array", "items": {"type": "integer"}},
                "notes": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "unavailable_item",
        "description": "mark: el producto pedido no existe; skip: el cliente aceptó seguir sin él.",
        "parameters": {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": ["mark", "skip"]}, "query": {"type": "string"}},
            "required": ["action", "query"],
        },
    },
    {
        "name": "resolve_delivery_address",
        "description": "Candidatos de calle y colonia en el catálogo; no confirma nada.",
        "parameters": {
            "type": "object",
            "properties": {k: {"type": "string"} for k in ("street", "number", "interior_number", "colony", "city", "postal_code", "references")},
            "required": ["street", "number"],
        },
    },
    {
        "name": "confirm_delivery_address",
        "description": "Guarda el domicilio elegido tras un sí del cliente.",
        "parameters": {
            "type": "object",
            "properties": {"street_id": {"type": "integer"}, "settlement_id": {"type": "integer"}, "confirmed": {"type": "boolean"}},
            "required": ["street_id", "confirmed"],
        },
    },
    {
        "name": "quote_order",
        "description": "Calcula el total; léelo al cliente antes de pedir su sí.",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {"type": "string"},
                "order_type": {"type": "string", "enum": ["pickup", "delivery"]},
                "payment_method": {"type": "string", "enum": ["cash", "card"]},
                "cash_change_for": {"type": "string", "description": "Solo envío en efectivo: con cuánto paga."},
                "delivery_address_parts": {
                    "type": "object",
                    "properties": {k: {"type": "string"} for k in ("street", "number", "colony", "city", "references")},
                    "required": ["street", "number", "colony", "city"],
                },
                "notes": {"type": "string"},
            },
            "required": ["customer_name", "order_type", "payment_method"],
        },
    },
    {
        "name": "submit_order",
        "description": "Crea el pedido tras el sí explícito a la cotización vigente.",
        "parameters": {
            "type": "object",
            "properties": {"confirmation_token": {"type": "string"}, "confirmed": {"type": "boolean"}},
            "required": ["confirmation_token", "confirmed"],
        },
    },
    {
        "name": "get_my_order_status",
        "description": "Estado y minutos restantes del pedido de hoy de quien llama.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "get_business_info",
        "description": "Datos del negocio que no están en tus instrucciones; solo si preguntan.",
        "parameters": {
            "type": "object",
            "properties": {"topic": {"type": "string", "enum": ["horario", "ubicacion", "entrega", "promociones", "politicas", "preguntas"]}},
            "required": ["topic"],
        },
    },
    {
        "name": "transfer_to_human",
        "description": "Pasa la llamada a una persona del negocio.",
        "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}},
    },
]


_ADDRESS_CATALOG_TOOLS = {"resolve_delivery_address", "confirm_delivery_address"}


def voice_function_declarations(business) -> list[dict[str, Any]]:
    """Only the tools this business can use: every declaration is re-read and billed on each turn."""
    settings = getattr(business, "settings", None)
    address_mode = getattr(settings, "voice_address_mode", "off") if settings else "off"
    delivery = bool(getattr(settings, "delivery_enabled", False)) if settings else False
    skip = set()
    if not (settings and settings.voice_menu_v2_enabled):
        skip.add("list_menu_categories")
    if address_mode == "off" or not delivery:
        skip |= _ADDRESS_CATALOG_TOOLS
    if address_mode == "shadow":
        skip.add("confirm_delivery_address")
    if not getattr(business, "human_transfer_number", None):
        skip.add("transfer_to_human")
    return [item for item in VOICE_FUNCTION_DECLARATIONS if item["name"] not in skip]


def _money(value: Decimal | str | int | float) -> str:
    return f"{Decimal(str(value)):.2f}"


_modifier_label = modifier_label


def _product_payload(product: Product) -> dict[str, Any]:
    # Tool results stay in the conversation and are re-read every turn: only what the bot acts on.
    modifiers = sorted((item for item in product.modifiers if item.is_active), key=lambda row: (row.sort_order, row.id))
    payload: dict[str, Any] = {"id": product.id, "name": product.name, "price": _money(product.price)}
    if product.is_sold_out:
        payload["sold_out"] = True
    includes = {item.name: item.id for item in modifiers if item.action == "remove"}
    if includes:
        payload["includes"] = includes
    options = []
    for item in modifiers:
        if item.action == "remove":
            continue
        option: dict[str, Any] = {"id": item.id, "label": _modifier_label(item), "group": item.group_name}
        if item.price:
            option["price"] = _money(item.price)
            if item.action == "choice":
                option["total"] = _money(Decimal(str(product.price)) + Decimal(str(item.price)))
        if item.is_required:
            option["required"] = True
        options.append(option)
    if options:
        payload["options"] = options
    return payload


class MenuResolver:
    @staticmethod
    def normalize(value: Any) -> str:
        text = unicodedata.normalize("NFKD", str(value or "").casefold())
        text = "".join(char for char in text if not unicodedata.combining(char))
        return " ".join("".join(char if char.isalnum() else " " for char in text).split())

    STOPWORDS = {"de", "del", "la", "las", "el", "los", "con", "y", "un", "una", "unos", "unas", "al"}

    @classmethod
    def loose(cls, value: Any) -> str:
        # "unos tacos de pastor" and "taco pastor" compare equal: drop fillers and plural endings.
        words = []
        for word in cls.normalize(value).split():
            if word in cls.STOPWORDS:
                continue
            if len(word) > 4 and word.endswith("es") and word[-3] not in "aeiou":
                word = word[:-2]
            elif len(word) > 3 and word.endswith("s"):
                word = word[:-1]
            words.append(word)
        return " ".join(words)

    @classmethod
    def resolve(cls, query: str, products: list[Product]) -> dict[str, Any]:
        normalized_query = cls.normalize(query)
        loose_query = cls.loose(query)
        if not normalized_query:
            return {"status": "not_found", "candidates": []}

        by_product: dict[int, tuple[Product, float, str]] = {}
        for product in products:
            names = [(product.name, "canonical")]
            names.extend((str(alias), "alias") for alias in (product.aliases or []))
            best = (product, 0.0, "fuzzy")
            for name, kind in names:
                normalized_name = cls.normalize(name)
                if not normalized_name:
                    continue
                loose_name = cls.loose(name)
                if normalized_query == normalized_name or (loose_query and loose_query == loose_name):
                    score = 1.0
                else:
                    score = max(
                        SequenceMatcher(None, normalized_query, normalized_name).ratio(),
                        SequenceMatcher(None, loose_query, loose_name).ratio() if loose_query and loose_name else 0.0,
                    )
                if score > best[1]:
                    best = (product, score, "exact" if score == 1.0 else kind)
            if best[1] >= 0.78:
                by_product[product.id] = best

        ranked = sorted(by_product.values(), key=lambda row: (-row[1], row[0].name.casefold(), row[0].id))
        candidates = [
            {
                "id": item.id,
                "name": item.name,
                "category": item.category.name if item.category else None,
                "score": round(score, 3),
                "match": kind,
                "available": not bool(getattr(item, "is_sold_out", False)),
            }
            for item, score, kind in ranked[:5]
        ]
        if not candidates:
            status = "not_found"
        elif len(candidates) == 1 and candidates[0]["match"] == "exact":
            status = "exact_match"
        elif (
            candidates[0]["score"] >= 0.91
            and (len(candidates) == 1 or candidates[0]["score"] - candidates[1]["score"] >= 0.12)
        ):
            status = "single_candidate"
        else:
            status = "ambiguous"
        return {"status": status, "candidates": candidates}


def _format_delivery_address(captured: dict[str, Any], selected: dict[str, Any] | None = None) -> str:
    street_name = selected.get("street_name") if selected else captured.get("street")
    street_type = (selected.get("street_type") or "").capitalize() if selected else None
    street = " ".join(part for part in (street_type, street_name) if part)
    number = str(captured.get("number") or "").strip()
    interior = str(captured.get("interior_number") or "").strip()
    colony_name = (selected.get("settlement_name") if selected else None) or captured.get("colony")
    colony_type = (selected.get("settlement_type") or "").capitalize() if selected and selected.get("settlement_name") else None
    colony = " ".join(part for part in (colony_type, colony_name) if part)
    locality = (
        selected.get("locality_name") if selected else None
    ) or str(captured.get("city") or "").strip()
    pieces = [f"{street} {number}".strip()]
    if interior:
        pieces[0] += f", interior {interior}"
    # Catalog colonias already carry their type ("Fraccionamiento Los Pinos").
    pieces.extend([colony if colony_type else (f"colonia {colony}" if colony else ""), locality])
    address = ", ".join(part for part in pieces if part)
    references = str(captured.get("references") or "").strip()
    if references:
        address += f". Referencias: {references}"
    return address


def _structured_address(
    business,
    captured: dict[str, Any],
    selected: dict[str, Any] | None,
    *,
    status: str,
) -> dict[str, Any]:
    return {
        "delivery_street_type": selected.get("street_type") if selected else None,
        "delivery_street_name": selected.get("street_name") if selected else captured.get("street"),
        "delivery_exterior_number": captured.get("number"),
        "delivery_interior_number": captured.get("interior_number") or None,
        "delivery_settlement_type": selected.get("settlement_type") if selected else None,
        "delivery_settlement_name": (selected.get("settlement_name") if selected else None) or captured.get("colony") or None,
        "delivery_postal_code": captured.get("postal_code") or None,
        "delivery_locality": (
            selected.get("locality_name") if selected else None
        ) or captured.get("city") or business.locality_name,
        "delivery_municipality": business.municipality_name,
        "delivery_state": business.state_name,
        "delivery_country": "México" if business.country_code == "MX" else business.country_code,
        "delivery_references": captured.get("references") or None,
        "address_resolution_status": status,
    }


class OrderTools:
    def __init__(self, *, session, business, call_log, twilio_adapter) -> None:
        self.session = session
        self.business = business
        self.call_log = call_log
        self.twilio_adapter = twilio_adapter

    def execute(self, tool_name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments or {}
        handlers = {
            "list_menu_categories": self._list_menu_categories,
            "search_menu": self._search_menu,
            "resolve_menu_item": self._resolve_menu_item,
            "get_item_options": self._get_item_options,
            "get_cart": self._get_cart,
            "resolve_unavailable_item": self._resolve_unavailable_item,
            "mark_unavailable_item": self._mark_unavailable_item,
            "add_to_cart": self._add_to_cart,
            "update_cart_line": self._update_cart_line,
            "remove_item": self._remove_item,
            "resolve_delivery_address": self._resolve_delivery_address,
            "confirm_delivery_address": self._confirm_delivery_address,
            "quote_order": self._quote_order,
            "submit_order": self._submit_order,
            "transfer_to_human": self._transfer_to_human,
            "get_business_info": self._get_business_info,
            "get_my_order_status": self._get_my_order_status,
            "cart": self._cart,
            "unavailable_item": self._unavailable_item,
        }
        handler = handlers.get(tool_name)
        if not handler:
            return {"ok": False, "error": f"La herramienta {tool_name} no existe."}
        try:
            return handler(args)
        except OrderValidationError as exc:
            return {"ok": False, "error": str(exc)}

    def _cart(self, args: dict[str, Any]) -> dict[str, Any]:
        action = args.get("action")
        if action == "add":
            return self._add_to_cart({"id": args.get("id"), "qty": args.get("qty", 1), "modifiers": args.get("modifiers") or [], "notes": args.get("notes")})
        if action == "update":
            return self._update_cart_line({key: args[key] for key in ("line_id", "qty", "modifiers", "notes") if key in args})
        if action == "remove":
            return self._remove_item({"id": args.get("line_id")})
        if action == "view":
            return self._get_cart(args)
        raise OrderValidationError("Acción de carrito no válida.")

    def _unavailable_item(self, args: dict[str, Any]) -> dict[str, Any]:
        if args.get("action") == "mark":
            return self._mark_unavailable_item(args)
        if args.get("action") == "skip":
            return self._resolve_unavailable_item(args)
        raise OrderValidationError("Acción no válida.")

    def _get_business_info(self, args: dict[str, Any]) -> dict[str, Any]:
        from app.services.voice_runtime import build_business_voice_context, business_open_status, week_hours_text

        context = build_business_voice_context(self.business)
        settings = context["settings"]
        topic = str(args.get("topic") or "")
        sections = {
            "horario": {"hours": week_hours_text(self.business), "now": business_open_status(self.business)["status"]},
            "ubicacion": {"address": context["address"], "phone": context["phone"], "location": context["location"]},
            "entrega": {
                "delivery_enabled": settings["delivery_enabled"],
                "zones": context["delivery_zone_coverage"],
                "delivery_fee": settings["delivery_fee"],
                "free_delivery_from": settings["free_delivery_threshold"],
                "minimum_order": settings["minimum_order_delivery"],
                "estimated_time": context["estimated_delivery_time"],
                "prep_minutes": settings["estimated_prep_time_minutes"],
                "cash_only_from": settings["cash_only_threshold"],
                "requires_prepayment": settings["require_prepayment"],
            },
            "promociones": {"promotions": context["promotions"], "menu_rules": context["menu_rules"]},
            "politicas": {"policies": context["policies"]},
            "preguntas": {"faqs": context["faqs"]},
        }
        if topic not in sections:
            raise OrderValidationError("Tema no válido.")
        return {"ok": True, "topic": topic, **sections[topic]}

    def _list_menu_categories(self, args: dict[str, Any]) -> dict[str, Any]:
        del args
        rows = (
            Category.query.filter_by(business_id=self.session.tenant_id, is_active=True)
            .order_by(Category.sort_order, Category.name)
            .all()
        )
        return {
            "ok": True,
            "categories": [
                {
                    "id": row.id,
                    "name": row.name,
                    "description": row.description,
                    "product_count": Product.query.filter_by(
                        business_id=self.session.tenant_id,
                        category_id=row.id,
                        is_active=True,
                    ).count(),
                }
                for row in rows
            ],
        }

    def _search_menu(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()[:120]
        normalized_query = MenuResolver.normalize(query).strip()
        if normalized_query in {
            "menu",
            "productos",
            "que tienen",
            "que hay",
            "todo",
        }:
            query = ""
        products = Product.query.filter_by(
            business_id=self.session.tenant_id,
            is_active=True,
        ).outerjoin(Category, Product.category_id == Category.id)
        if query:
            escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            products = products.filter(
                or_(
                    Product.name.ilike(f"%{escaped}%", escape="\\"),
                    Product.description.ilike(f"%{escaped}%", escape="\\"),
                    Category.name.ilike(f"%{escaped}%", escape="\\"),
                )
            )
        category_id = args.get("category_id")
        if category_id is not None:
            try:
                category_id = int(category_id)
            except (TypeError, ValueError) as exc:
                raise OrderValidationError("La categoría del menú no es válida.") from exc
            if not Category.query.filter_by(id=category_id, business_id=self.session.tenant_id, is_active=True).first():
                raise OrderValidationError("La categoría del menú no está disponible.")
            products = products.filter(Product.category_id == category_id)
        try:
            page = max(1, min(int(args.get("page", 1)), 50))
        except (TypeError, ValueError):
            page = 1
        page_size = 12
        total = products.count()
        rows = products.order_by(Product.name, Product.id).offset((page - 1) * page_size).limit(page_size).all()
        if query and not rows and category_id is None:
            # Spoken names rarely match the menu text exactly ("taco pastor" vs "Tacos de pastor").
            active = Product.query.filter_by(business_id=self.session.tenant_id, is_active=True).all()
            by_id = {item.id: item for item in active}
            rows = [by_id[row["id"]] for row in MenuResolver.resolve(query, active)["candidates"]]
            total = len(rows)
        items = [_product_payload(item) for item in rows]
        result: dict[str, Any] = {"ok": True, "items": items}
        if page * page_size < total:
            result["next_page"] = page + 1
        if query and not items:
            result["not_found"] = query
        return result

    def _resolve_menu_item(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()[:120]
        if not query:
            raise OrderValidationError("Falta el nombre del producto.")
        products = Product.query.filter_by(
            business_id=self.session.tenant_id,
            is_active=True,
        ).all()
        matches = MenuResolver.resolve(query, products)
        return {"ok": True, "query": query, **matches}

    def _product(self, raw_id: Any) -> Product:
        try:
            product_id = int(raw_id)
        except (TypeError, ValueError) as exc:
            raise OrderValidationError("El ID de producto es inválido.") from exc
        product = Product.query.filter_by(
            id=product_id,
            business_id=self.session.tenant_id,
            is_active=True,
        ).first()
        if not product or product.is_sold_out:
            raise OrderValidationError("Ese producto no está disponible.")
        return product

    def _get_item_options(self, args: dict[str, Any]) -> dict[str, Any]:
        try:
            product_id = int(args.get("id"))
        except (TypeError, ValueError) as exc:
            raise OrderValidationError("El ID de producto es inválido.") from exc
        product = Product.query.filter_by(
            id=product_id,
            business_id=self.session.tenant_id,
            is_active=True,
        ).first()
        if not product:
            raise OrderValidationError("Ese producto no está disponible.")
        return {"ok": True, "item": _product_payload(product)}

    def _get_cart(self, args: dict[str, Any]) -> dict[str, Any]:
        del args
        return {"ok": True, "cart": self._cart_summary()}

    def _resolve_unavailable_item(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()
        if not query:
            raise OrderValidationError("Falta indicar qué producto no disponible se omitirá.")
        normalized = MenuResolver.normalize(query)
        before = len(self.session.unavailable_items)
        self.session.unavailable_items = [
            item for item in self.session.unavailable_items if MenuResolver.normalize(item) != normalized
        ]
        if len(self.session.unavailable_items) == before:
            raise OrderValidationError("Ese producto no está registrado como pendiente.")
        self._persist()
        return {
            "ok": True,
            "resolved": query,
            "remaining_unavailable_items": self.session.unavailable_items,
            "cart": self._cart_summary(),
        }

    def _mark_unavailable_item(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()[:120]
        if not query:
            raise OrderValidationError("Falta el producto que el cliente pidió.")
        products = Product.query.filter_by(
            business_id=self.session.tenant_id,
            is_active=True,
        ).all()
        resolution = MenuResolver.resolve(query, products)
        if resolution["status"] == "exact_match":
            match_id = resolution["candidates"][0]["id"]
            match = next((item for item in products if item.id == match_id), None)
            if not match or not match.is_sold_out:
                raise OrderValidationError("El producto tiene una coincidencia disponible en el menú; aclara cuál quiso decir.")
        elif resolution["status"] != "not_found":
            raise OrderValidationError("El producto tiene candidatos en el menú; aclara cuál quiso decir.")
        if all(MenuResolver.normalize(item) != MenuResolver.normalize(query) for item in self.session.unavailable_items):
            self.session.unavailable_items.append(query)
            self._persist()
        return {"ok": True, "pending_customer_decision": query}

    def _validated_modifiers(self, product: Product, raw_modifier_ids: Any) -> tuple[list[int], list[dict[str, Any]], Decimal]:
        return validate_modifiers(product, raw_modifier_ids)

    @staticmethod
    def _line_notes(raw: Any) -> str | None:
        return " ".join(str(raw or "").split())[:200] or None

    def _add_to_cart(self, args: dict[str, Any]) -> dict[str, Any]:
        product = self._product(args.get("id"))
        notes = self._line_notes(args.get("notes"))
        try:
            quantity = int(args.get("qty"))
        except (TypeError, ValueError) as exc:
            raise OrderValidationError("La cantidad o los modificadores son inválidos.") from exc
        if quantity < 1 or quantity > 99:
            raise OrderValidationError("La cantidad debe estar entre 1 y 99.")
        modifier_ids, modifiers, modifier_total = self._validated_modifiers(product, args.get("modifiers"))

        matching = next(
            (
                item
                for item in self.session.cart
                if item.get("product_id") == product.id
                and set(item.get("modifier_ids", [])) == set(modifier_ids)
                and item.get("notes") == notes
            ),
            None,
        )
        if matching:
            quantity += int(matching["quantity"])
            if quantity > 99:
                raise OrderValidationError("La cantidad acumulada no puede exceder 99.")
            matching["quantity"] = quantity
            matching["line_total"] = _money((product.price + modifier_total) * quantity)
            line = matching
        else:
            line = {
                "line_id": uuid4().hex[:12],
                "product_id": product.id,
                "name": product.name,
                "quantity": quantity,
                "unit_price": _money(product.price),
                "modifier_ids": modifier_ids,
                "modifiers": modifiers,
                "notes": notes,
                "line_total": _money((product.price + modifier_total) * quantity),
            }
            if product.id == getattr(self, "_upsell_product_id", None):
                # The customer took the suggestion the bot offered: counted as sold by the bot.
                line["is_upsell"] = True
                self._upsell_product_id = None
            self.session.cart.append(line)
        self.session.cart_changed()
        self._persist()
        return {"ok": True, "line_id": line["line_id"], "cart": self._cart_summary()}

    def _update_cart_line(self, args: dict[str, Any]) -> dict[str, Any]:
        line_id = str(args.get("line_id") or "").strip()
        line = next((item for item in self.session.cart if str(item.get("line_id")) == line_id), None)
        if not line:
            raise OrderValidationError("Esa línea ya no existe en el carrito.")
        product = self._product(line.get("product_id"))
        try:
            quantity = int(args.get("qty"))
        except (TypeError, ValueError) as exc:
            raise OrderValidationError("La cantidad final es inválida.") from exc
        if quantity < 1 or quantity > 99:
            raise OrderValidationError("La cantidad debe estar entre 1 y 99.")
        modifier_ids, modifiers, modifier_total = self._validated_modifiers(
            product,
            args.get("modifiers", line.get("modifier_ids", [])),
        )
        line.update({
            "name": product.name,
            "quantity": quantity,
            "unit_price": _money(product.price),
            "modifier_ids": modifier_ids,
            "modifiers": modifiers,
            "notes": self._line_notes(args["notes"]) if "notes" in args else line.get("notes"),
            "line_total": _money((product.price + modifier_total) * quantity),
        })
        self.session.cart_changed()
        self._persist()
        return {"ok": True, "cart": self._cart_summary()}

    def _remove_item(self, args: dict[str, Any]) -> dict[str, Any]:
        line_id = str(args.get("id") or "").strip()
        if not line_id:
            raise OrderValidationError("Falta el line_id del carrito.")
        before = len(self.session.cart)
        self.session.cart = [item for item in self.session.cart if str(item.get("line_id")) != line_id]
        if len(self.session.cart) == before:
            raise OrderValidationError("Esa línea ya no existe en el carrito.")
        self.session.cart_changed()
        self._persist()
        return {"ok": True, "cart": self._cart_summary()}

    def _address_mode(self) -> str:
        return getattr(self.business.settings, "voice_address_mode", "off") if self.business.settings else "off"

    @staticmethod
    def _address_text(args: dict[str, Any], key: str, max_length: int = 200) -> str:
        value = str(args.get(key) or "").strip()
        if len(value) > max_length:
            raise OrderValidationError(f"El campo de domicilio {key} es demasiado largo.")
        return value

    def _resolve_delivery_address(self, args: dict[str, Any]) -> dict[str, Any]:
        mode = self._address_mode()
        if mode == "off":
            raise OrderValidationError("La resolución de domicilios está desactivada para este negocio.")
        captured = {
            "street": self._address_text(args, "street"),
            "number": self._address_text(args, "number", 40),
            "interior_number": self._address_text(args, "interior_number", 40),
            "colony": self._address_text(args, "colony"),
            "city": self._address_text(args, "city", 160),
            "postal_code": self._address_text(args, "postal_code", 10),
            "references": self._address_text(args, "references", 500),
        }
        if not captured["street"] or not captured["number"]:
            raise OrderValidationError("Se requiere la calle y el número exterior para resolver el domicilio.")
        result = resolve_geo_address(
            business=self.business,
            street=captured["street"],
            colony=captured["colony"],
            city=captured["city"] or None,
        )
        address_state = {
            "captured": captured,
            "mode": mode,
            "status": result["status"],
            "coverage": result.get("coverage", "unknown"),
            "candidates": result.get("candidates", []),
            "localities": result.get("localities", []),
            "catalog_version_id": result.get("catalog_version_id"),
            "catalog_edition": result.get("catalog_edition"),
            "confirmed": False,
            "selected": None,
        }
        if result["status"] == "no_match":
            self.session.checkout["address_misses"] = int(self.session.checkout.get("address_misses", 0)) + 1
        if self.session.checkout.get("delivery_address_resolution") != address_state:
            self.session.checkout["delivery_address_resolution"] = address_state
            self.session.cart_changed()
            self._persist()
        response: dict[str, Any] = {
            "ok": True,
            "status": result["status"],
            "candidates": [
                {
                    "street_id": item["street_id"],
                    "settlement_id": item["settlement_id"],
                    "street": " ".join(part for part in (item.get("street_type"), item["street_name"]) if part),
                    "colony": item["settlement_name"],
                    "coverage": item.get("coverage"),
                }
                for item in result.get("candidates", [])[:3]
            ],
        }
        # A street missing from the catalog (new subdivision) must not block the order forever.
        if result["status"] == "no_match" and self.session.checkout.get("address_misses", 0) >= 2:
            response["continue_with_customer_words"] = True
        return response

    def _confirm_delivery_address(self, args: dict[str, Any]) -> dict[str, Any]:
        if self._address_mode() not in {"candidate", "enforce"}:
            raise OrderValidationError("Este negocio no requiere confirmar candidatos de domicilio.")
        if args.get("confirmed") is not True:
            raise OrderValidationError("El cliente debe confirmar el domicilio completo en voz alta.")
        state = self.session.checkout.get("delivery_address_resolution") or {}
        if state.get("status") not in {"exact_match", "single_candidate", "ambiguous"}:
            raise OrderValidationError("Primero resuelve el domicilio con el catálogo vigente.")
        try:
            street_id = int(args.get("street_id"))
            settlement_id = int(args["settlement_id"]) if args.get("settlement_id") not in (None, "", 0) else None
        except (TypeError, ValueError) as exc:
            raise OrderValidationError("El candidato de domicilio es inválido.") from exc
        selected = next(
            (
                candidate
                for candidate in state.get("candidates", [])
                if candidate.get("street_id") == street_id
                and candidate.get("settlement_id") == settlement_id
            ),
            None,
        )
        if not selected:
            raise OrderValidationError("La calle y colonia elegidas no pertenecen a los candidatos mostrados.")
        if state.get("catalog_version_id") != self.business.geo_catalog_version_id:
            raise OrderValidationError("El catálogo cambió; vuelve a resolver el domicilio.")
        street = GeoStreet.query.filter_by(
            id=street_id,
            catalog_version_id=self.business.geo_catalog_version_id,
        ).first()
        settlement = GeoSettlement.query.filter_by(
            id=settlement_id,
            catalog_version_id=self.business.geo_catalog_version_id,
        ).first() if settlement_id else None
        if (
            not street
            or street.locality_code != selected.get("locality_code")
            or (settlement_id and (
                not settlement
                or street.locality_code != settlement.locality_code
                or settlement.source_key != selected.get("settlement_key")
            ))
        ):
            raise OrderValidationError("El catálogo cambió; vuelve a resolver el domicilio.")
        captured = state.get("captured") or {}
        if not captured.get("number"):
            raise OrderValidationError("Falta el número exterior leído al cliente.")
        state["confirmed"] = True
        state["selected"] = selected
        state["coverage"] = selected.get("coverage", "unknown")
        self.session.checkout["delivery_address_resolution"] = state
        self.session.cart_changed()
        self._persist()
        return {
            "ok": True,
            "confirmed": True,
            "coverage": state["coverage"],
            "delivery_address": _format_delivery_address(captured, selected),
            "numbers_preserved_verbatim": True,
        }

    def _require_current_confirmed_address(self) -> dict[str, Any]:
        state = self.session.checkout.get("delivery_address_resolution") or {}
        selected = state.get("selected") or {}
        if (
            not state.get("confirmed")
            or not selected
            or state.get("catalog_version_id") != self.business.geo_catalog_version_id
        ):
            raise OrderValidationError("La dirección todavía no está confirmada con el catálogo vigente.")
        street = GeoStreet.query.filter_by(
            id=selected.get("street_id"),
            catalog_version_id=self.business.geo_catalog_version_id,
        ).first()
        settlement = GeoSettlement.query.filter_by(
            id=selected.get("settlement_id"),
            catalog_version_id=self.business.geo_catalog_version_id,
        ).first() if selected.get("settlement_id") else None
        if (
            not street
            or street.locality_code != selected.get("locality_code")
            or (selected.get("settlement_id") and (
                not settlement
                or street.locality_code != settlement.locality_code
                or settlement.source_key != selected.get("settlement_key")
            ))
        ):
            raise OrderValidationError("El catálogo cambió; vuelve a resolver el domicilio.")
        state["coverage"] = delivery_coverage_status(
            business=self.business,
            settlement_key=settlement.source_key,
            locality_code=settlement.locality_code,
            catalog_version_id=self.business.geo_catalog_version_id,
        ) if settlement else "unknown"
        selected["coverage"] = state["coverage"]
        state["selected"] = selected
        self.session.checkout["delivery_address_resolution"] = state
        return state

    def _closed_response(self) -> dict[str, Any] | None:
        from app.services.voice_runtime import business_open_status, week_hours_text

        if business_open_status(self.business)["open"]:
            return None
        message = getattr(self.business.bot_config, "after_hours_message", None) if self.business.bot_config else None
        return {
            "ok": False,
            "closed": True,
            "error": "El negocio está cerrado ahora; no se pueden tomar pedidos.",
            "message": message or "Ahorita estamos cerrados.",
            "hours": week_hours_text(self.business),
            "instruction": "Díselo al cliente con el mensaje y a qué hora abre. No tomes el pedido.",
        }

    def _get_my_order_status(self, args: dict[str, Any]) -> dict[str, Any]:
        del args
        status = caller_order_status(self.business, self.session.caller_phone)
        if not status:
            return {"ok": True, "found": False, "instruction": "No hay pedido de hoy con este número; pregunta a nombre de quién quedó o transfiere."}
        return {"ok": True, "found": True, **status}

    def _quote_order(self, args: dict[str, Any]) -> dict[str, Any]:
        closed = self._closed_response()
        if closed:
            return closed
        if str(args.get("payment_method") or "").strip() == "online":
            raise OrderValidationError("Por teléfono solo se acepta efectivo o tarjeta.")
        if self.session.unavailable_items:
            return {
                "ok": False,
                "error": "Hay productos solicitados que no están disponibles y todavía no se confirmó si se omiten.",
                "unavailable_items": self.session.unavailable_items,
                "instruction": "Dile al cliente cuáles no están disponibles. Si acepta continuar sin ellos, llama unavailable_item con action=skip por cada uno y vuelve a cotizar.",
                "cart": self._cart_summary(),
            }
        if not self.session.cart:
            return {
                "ok": False,
                "error": "No hay productos agregados todavía; no se perdió ningún pedido. Agrega el producto y la cantidad antes de cotizar.",
                "cart": self._cart_summary(),
            }

        order_type = str(args.get("order_type") or "").strip()
        address_parts = args.get("delivery_address_parts")
        address_state = self.session.checkout.get("delivery_address_resolution") or {}
        address_components = None
        if order_type == "delivery":
            unverified_fallback = (
                self._address_mode() == "candidate"
                and not address_state.get("confirmed")
                and int(self.session.checkout.get("address_misses", 0)) >= 2
            )
            if not unverified_fallback and (
                self._address_mode() in {"candidate", "enforce"}
                or address_state.get("mode") in {"candidate", "enforce"}
            ):
                address_state = self._require_current_confirmed_address()
                if not address_state.get("confirmed") or not address_state.get("selected"):
                    raise OrderValidationError("La dirección todavía no está confirmada por el cliente.")
                if isinstance(address_parts, dict):
                    captured = address_state.get("captured") or {}
                    # Only a different house number means a different address; the street may be
                    # re-spelled by the model, and colonia/references often arrive after resolving.
                    said_number = self._address_text(address_parts, "number", 40)
                    if said_number and captured.get("number") and normalize_address_name(said_number) != normalize_address_name(captured["number"]):
                        raise OrderValidationError("Cambió el número; vuelve a resolver y confirmar la dirección.")
                    for key in ("interior_number", "colony", "city", "postal_code", "references"):
                        if not captured.get(key) and self._address_text(address_parts, key):
                            captured[key] = self._address_text(address_parts, key, 500 if key == "references" else 160)
                    address_state["captured"] = captured
                if (
                    self._address_mode() == "enforce" or address_state.get("mode") == "enforce"
                ) and address_state.get("coverage") != "in_coverage":
                    raise OrderValidationError("La cobertura de entrega no está confirmada para esa colonia.")
                captured = address_state["captured"]
                selected = address_state["selected"]
                delivery_address = _format_delivery_address(captured, selected)
                address_components = _structured_address(
                    self.business,
                    captured,
                    selected,
                    status="confirmed",
                )
            elif isinstance(address_parts, dict):
                labels = {
                    "street": "la calle",
                    "number": "el número",
                    "colony": "la colonia",
                    "city": "la ciudad",
                }
                captured = {
                    "street": self._address_text(address_parts, "street"),
                    "number": self._address_text(address_parts, "number", 40),
                    "interior_number": self._address_text(address_parts, "interior_number", 40),
                    "colony": self._address_text(address_parts, "colony"),
                    "city": self._address_text(address_parts, "city", 160),
                    "postal_code": self._address_text(address_parts, "postal_code", 10),
                    "references": self._address_text(address_parts, "references", 500),
                }
                missing = [label for key, label in labels.items() if not captured[key]]
                if missing:
                    raise OrderValidationError(f"Falta confirmar {', '.join(missing)}.")
                delivery_address = _format_delivery_address(captured)
                address_components = _structured_address(
                    self.business,
                    captured,
                    None,
                    status=(
                        f"shadow_{address_state.get('status', 'not_checked')}"
                        if self._address_mode() == "shadow"
                        else "legacy_unverified"
                    ),
                )
            else:
                delivery_address = str(args.get("delivery_address") or "").strip() or None
                address_components = None
        else:
            delivery_address = None

        checkout = {
            "customer_name": str(args.get("customer_name") or "").strip(),
            "order_type": order_type,
            "payment_method": str(args.get("payment_method") or "").strip(),
            "delivery_address": delivery_address,
            "cash_change_for": str(args.get("cash_change_for") or "").strip() or None,
            "notes": str(args.get("notes") or "").strip() or None,
            "delivery_address_components": address_components,
            "delivery_address_resolution": address_state,
        }
        if checkout != self.session.checkout:
            self.session.cart_changed()
        self.session.checkout = checkout
        quote = quote_voice_order(
            business=self.business,
            cart=self.session.cart,
            checkout=self.session.checkout,
        )
        token = secrets.token_urlsafe(12)
        self.session.set_quote(quote, token)
        self._persist()
        extra: dict[str, Any] = {}
        estimate = estimate_ready_minutes(self.business)
        if estimate["minutes"]:
            extra["estimated_minutes"] = estimate["minutes"]
        if estimate["busy"]:
            extra["busy"] = {"extra_minutes": estimate["extra_minutes"]}
        if not getattr(self, "_upsell_offered", False):
            # Offered once per call; the next cart add of this product is marked as an upsell.
            self._upsell_offered = True
            suggestion = suggest_upsell(self.business, [line.get("product_id") for line in self.session.cart])
            if suggestion:
                self._upsell_product_id = suggestion["id"]
                extra["suggestion"] = {key: suggestion[key] for key in ("id", "name", "price")}
        return {
            "ok": True,
            **quote,
            **extra,
            "confirmation_token": token,
            "requires_explicit_confirmation": True,
            "instruction": "Lee el resumen y total; pregunta si confirma. No envíes aún el pedido.",
        }

    def _submit_order(self, args: dict[str, Any]) -> dict[str, Any]:
        if args.get("confirmed") is not True:
            raise OrderValidationError("Se requiere una confirmación explícita del cliente.")
        if not self.session.quote_is_current:
            raise OrderValidationError("La cotización venció; vuelve a cotizar el carrito.")
        if not secrets.compare_digest(
            str(args.get("confirmation_token") or ""),
            str(self.session.confirmation_token),
        ):
            raise OrderValidationError("El token de confirmación no corresponde a la cotización vigente.")
        closed = self._closed_response()
        if closed:
            return closed

        address_state = self.session.checkout.get("delivery_address_resolution") or {}
        if (
            self.session.checkout.get("order_type") == "delivery"
            and (
                self._address_mode() in {"candidate", "enforce"}
                or address_state.get("mode") in {"candidate", "enforce"}
            )
        ):
            current_address = self._require_current_confirmed_address()
            if (
                self._address_mode() == "enforce" or current_address.get("mode") == "enforce"
            ) and current_address.get("coverage") != "in_coverage":
                raise OrderValidationError("La cobertura de entrega cambió; vuelve a cotizar o elige recoger en tienda.")

        current_quote = quote_voice_order(
            business=self.business,
            cart=self.session.cart,
            checkout=self.session.checkout,
        )
        if current_quote != self.session.quoted_order:
            self.session.cart_changed()
            self._persist()
            raise OrderValidationError("El menú o el total cambió; vuelve a cotizar y confirma de nuevo.")

        order, already_created = submit_voice_order(
            business=self.business,
            call_log=self.call_log,
            caller_phone=self.session.caller_phone,
            quote=current_quote,
        )
        # Commit the order before flagging the hangup: a failed commit must not end the call.
        db.session.commit()
        self.session.state = "order_submitted"
        self.session.hangup_after_response = True
        self._persist()
        return {
            "ok": True,
            "order_id": order.id,
            "folio": order.folio,
            "total": _money(order.total),
            "already_created": already_created,
        }

    def _transfer_to_human(self, args: dict[str, Any]) -> dict[str, Any]:
        target = normalize_phone_number(self.business.human_transfer_number)
        twilio_number = normalize_phone_number(self.business.twilio_phone_number)
        if not target:
            raise OrderValidationError("Este negocio no tiene un número humano configurado.")
        if target == twilio_number:
            raise OrderValidationError("El número humano no puede ser el mismo número de Twilio.")

        # Only flag the transfer once Twilio accepted it; a failed update keeps the bot on the line.
        self.twilio_adapter.transfer_to_human(
            call_sid=self.session.call_sid,
            phone_number=target,
        )
        self.session.transfer_requested = True
        self.session.state = "transferring"
        self._persist()
        return {"ok": True, "transferring": True, "reason": str(args.get("reason") or "")[:160]}

    def _cart_summary(self) -> dict[str, Any]:
        subtotal = sum(
            (Decimal(str(item.get("line_total") or "0")) for item in self.session.cart),
            Decimal("0.00"),
        )
        lines = []
        for item in self.session.cart:
            line: dict[str, Any] = {"line_id": item["line_id"], "name": item["name"], "qty": item["quantity"], "total": item["line_total"]}
            if item.get("modifiers"):
                line["options"] = [modifier["name"] for modifier in item["modifiers"]]
            if item.get("notes"):
                line["notes"] = item["notes"]
            lines.append(line)
        summary: dict[str, Any] = {"lines": lines, "subtotal": _money(subtotal), "needs_quote": not self.session.quote_is_current}
        if self.session.unavailable_items:
            summary["pending_unavailable"] = self.session.unavailable_items
        return summary

    def _persist(self) -> None:
        self.call_log.session_state = self.session.state
        self.call_log.transfer_requested = self.session.transfer_requested
        self.call_log.draft_cart = self.session.to_draft_payload()


def record_voice_tool_call(
    call_log: Any,
    tool_name: str,
    arguments: dict[str, Any] | None,
    response: dict[str, Any],
) -> None:
    if not call_log:
        return
    sensitive_fields = {
        "confirmation_token", "customer_name", "delivery_address", "delivery_address_parts",
        "phone_number", "street", "number", "interior_number", "colony", "city",
        "postal_code", "references", "street_name", "settlement_name", "locality_name",
        "canonical_address", "delivery_address_components", "delivery_street_type",
        "delivery_street_name", "delivery_exterior_number", "delivery_interior_number",
        "delivery_settlement_type", "delivery_settlement_name", "delivery_postal_code",
        "delivery_locality", "delivery_municipality", "delivery_state", "delivery_country",
        "delivery_references",
    }

    def redact(value):
        if isinstance(value, dict):
            return {
                key: "[redacted]" if str(key).casefold() in sensitive_fields else redact(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [redact(item) for item in value]
        return value

    safe_arguments = redact(arguments or {})
    safe_response = redact(response)
    call_log.tool_calls.append(
        CallLogToolCall(
            tool_name=tool_name,
            payload={"arguments": safe_arguments, "response": safe_response},
        )
    )
