"""Starter content by restaurant type, copied into a new business so it can take calls the same day."""

from datetime import time
from decimal import Decimal

from app.extensions import db

_EVERY_DAY = [(day, time(13), time(23)) for day in range(7)]

TEMPLATES = {
    "taqueria": {
        "label": "Taquería",
        "welcome": "Gracias por llamar, ¿qué le preparamos?",
        "instructions": "Pregunta tortilla (maíz o harina) y si lleva todo (cebolla, cilantro, salsa).",
        "prep_minutes": 20,
        "hours": [(day, time(18), time(23, 59)) for day in range(7)],
        "faqs": [("¿Tienen servicio a domicilio?", "Sí, dentro de nuestra zona de entrega."), ("¿Las salsas pican?", "La roja pica más que la verde.")],
        "policies": ["Los pedidos se preparan al momento."],
        "menu": [
            ("Tacos", [("Taco de asada", 30, [("Tortilla", "Maíz", 0), ("Tortilla", "Harina", 5)]), ("Taco de pastor", 25, [("Tortilla", "Maíz", 0), ("Tortilla", "Harina", 5)])]),
            ("Bebidas", [("Agua de horchata", 30, [("Tamaño", "Chica", 0), ("Tamaño", "Grande", 15)]), ("Refresco", 25, [])]),
        ],
    },
    "pizzeria": {
        "label": "Pizzería",
        "welcome": "Gracias por llamar, ¿qué pizza le preparamos?",
        "instructions": "Pregunta siempre el tamaño de la pizza.",
        "prep_minutes": 30,
        "hours": _EVERY_DAY,
        "faqs": [("¿Tienen orilla rellena?", "Sí, con costo extra."), ("¿Cuánto tarda?", "Alrededor de 30 minutos más el envío.")],
        "policies": ["Las pizzas mitad y mitad cobran la especialidad más cara."],
        "menu": [
            ("Pizzas", [("Pizza de pepperoni", 160, [("Tamaño", "Mediana", 0), ("Tamaño", "Grande", 60)]), ("Pizza hawaiana", 170, [("Tamaño", "Mediana", 0), ("Tamaño", "Grande", 60)])]),
            ("Complementos", [("Papas gajo", 80, []), ("Refresco 2 L", 50, [])]),
        ],
    },
    "sushi": {
        "label": "Sushi",
        "welcome": "Gracias por llamar, ¿qué rollos le preparamos?",
        "instructions": "Pregunta si lo quiere empanizado o natural cuando aplique.",
        "prep_minutes": 25,
        "hours": _EVERY_DAY,
        "faqs": [("¿Tienen rollos sin mariscos?", "Sí, el de pollo y el de queso."), ("¿Incluye soya?", "Sí, cada rollo incluye soya.")],
        "policies": ["El jengibre y el wasabi van incluidos."],
        "menu": [
            ("Rollos", [("Rollo California", 120, [("Preparación", "Natural", 0), ("Preparación", "Empanizado", 15)]), ("Rollo de pollo", 125, [("Preparación", "Natural", 0), ("Preparación", "Empanizado", 15)])]),
            ("Entradas", [("Kushiage", 90, []), ("Gohan", 95, [])]),
        ],
    },
}


def template_list() -> list[dict]:
    return [{"key": key, "label": item["label"]} for key, item in TEMPLATES.items()]


def apply_template(business, key: str) -> None:
    """Copies FAQ, policies, bot, settings, hours and an example menu. Only into a business without products."""
    from app.models import BotConfig, BusinessHour, BusinessPolicy, BusinessSetting, Category, FAQ, Product, ProductModifier

    template = TEMPLATES.get(key)
    if not template:
        raise ValueError("Plantilla desconocida.")
    if Product.query.filter_by(business_id=business.id).first():
        raise ValueError("El negocio ya tiene productos.")

    settings = business.settings or BusinessSetting(business_id=business.id)
    settings.estimated_prep_time_minutes = template["prep_minutes"]
    db.session.add(settings)
    bot = business.bot_config or BotConfig(business_id=business.id)
    bot.welcome_message = bot.welcome_message or template["welcome"]
    bot.special_instructions = bot.special_instructions or template["instructions"]
    db.session.add(bot)
    if not business.hours:
        for day, opens, closes in template["hours"]:
            db.session.add(BusinessHour(business_id=business.id, day_of_week=day, open_time=opens, close_time=closes))
    for position, (question, answer) in enumerate(template["faqs"]):
        db.session.add(FAQ(business_id=business.id, question=question, answer=answer, sort_order=position))
    for text in template["policies"]:
        db.session.add(BusinessPolicy(business_id=business.id, text=text))
    existing = {category.name.casefold(): category for category in business.categories}
    for position, (category_name, products) in enumerate(template["menu"]):
        category = existing.get(category_name.casefold())
        if not category:
            category = Category(business_id=business.id, name=category_name, sort_order=position)
            db.session.add(category)
            db.session.flush()
        for name, price, modifiers in products:
            product = Product(business_id=business.id, category_id=category.id, name=name, price=Decimal(price))
            for order, (group, option, extra) in enumerate(modifiers):
                product.modifiers.append(
                    ProductModifier(name=option, group_name=group, price=Decimal(extra), sort_order=order, is_required=True)
                )
            db.session.add(product)
