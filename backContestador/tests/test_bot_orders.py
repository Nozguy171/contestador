"""Order math, schedule, stock, upsell and prompt snapshots against an in-memory SQLite DB."""

import os
import unittest
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from app import create_app
from app.extensions import db
from app.models import (
    BotConfig,
    Business,
    BusinessHour,
    BusinessPromotion,
    BusinessSetting,
    Category,
    InventoryItem,
    Order,
    OrderItem,
    Product,
    ProductIngredient,
    ProductModifier,
)
from app.models.enums import OrderStatus, OrderType, PaymentMethod
from app.services.call_session import CallSession
from app.services.inventory import cart_stock_shortages, refresh_auto_sold_out
from app.services.orders import (
    MINUTES_PER_OPEN_ORDER,
    OrderValidationError,
    caller_order_status,
    create_order_from_quote,
    estimate_ready_minutes,
    quote_voice_order,
    suggest_upsell,
    validate_modifiers,
)
from app.services.promotions import calculate_best_promotion
from app.services.voice_runtime import business_open_status, build_gemini_system_prompt, week_hours_text
from app.services.voice_tools import OrderTools

SNAPSHOTS = Path(__file__).parent / "snapshots"
# Monday 30 Nov 2026, 13:30 in Tijuana (UTC-8).
NOW = datetime(2026, 11, 30, 21, 30, tzinfo=timezone.utc)


class DbTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.business = Business(name="Tacos El Güero", locality_name="Mexicali")
        self.business.settings = BusinessSetting(
            delivery_fee=Decimal("30"),
            minimum_order_delivery=Decimal("100"),
            free_delivery_threshold=Decimal("300"),
            estimated_prep_time_minutes=20,
            timezone="America/Tijuana",
        )
        db.session.add(self.business)
        db.session.flush()
        self.category = Category(business_id=self.business.id, name="Tacos")
        db.session.add(self.category)
        db.session.flush()
        self.taco = self.product("Taco de asada", "25")
        self.soda = self.product("Refresco", "20")
        self.fries = self.product("Papas", "35")
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def product(self, name, price, **extra):
        item = Product(business_id=self.business.id, category_id=self.category.id, name=name, price=Decimal(price), **extra)
        db.session.add(item)
        db.session.flush()
        return item

    def checkout(self, **overrides):
        return {"customer_name": "Ana", "order_type": "pickup", "payment_method": "cash", **overrides}

    def order(self, products, status=OrderStatus.DELIVERED, phone="+526861112233", created_at=None):
        order = Order(
            business_id=self.business.id, folio=f"F{Order.query.count() + 1}", customer_name="Ana",
            phone_number=phone, type=OrderType.PICKUP, status=status, payment_method=PaymentMethod.CASH,
            total=Decimal("50"),
        )
        if created_at:
            order.created_at = created_at
        for product in products:
            order.items.append(OrderItem(product_id=product.id, name_snapshot=product.name, quantity=1, price=product.price, line_total=product.price))
        db.session.add(order)
        db.session.commit()
        return order


class QuoteVoiceOrderTableTests(DbTestCase):
    def test_quote_cases(self):
        promo_kwargs = dict(name="2x1 tacos", text="2x1 en tacos", promotion_type="two_for_one", scope_type="product")
        cases = [
            # (name, cart [(product, qty)], checkout overrides, expected {field: value} or error fragment)
            ("pickup sin envío", [("taco", 2)], {}, {"subtotal": "50.00", "delivery_fee": "0.00", "total": "50.00"}),
            ("envío cobrado", [("taco", 4)], {"order_type": "delivery", "delivery_address": "Calle 1"}, {"delivery_fee": "30.00", "total": "130.00"}),
            ("bajo el mínimo", [("taco", 2)], {"order_type": "delivery", "delivery_address": "Calle 1"}, "mínimo"),
            ("envío gratis", [("taco", 12)], {"order_type": "delivery", "delivery_address": "Calle 1"}, {"delivery_fee": "0.00", "total": "300.00"}),
            ("sin dirección", [("taco", 4)], {"order_type": "delivery"}, "dirección"),
            ("efectivo con cambio", [("taco", 4)], {"order_type": "delivery", "delivery_address": "Calle 1", "cash_change_for": "200"}, {"change_due": "70.00"}),
            ("cambio insuficiente", [("taco", 4)], {"order_type": "delivery", "delivery_address": "Calle 1", "cash_change_for": "100"}, "al menos"),
            ("tarjeta no aceptada a domicilio", [("taco", 4)], {"order_type": "delivery", "delivery_address": "Calle 1", "payment_method": "card"}, "no está habilitado"),
            ("tarjeta al recoger", [("taco", 1)], {"payment_method": "card"}, {"total": "25.00"}),
            ("pago en línea apagado", [("taco", 1)], {"payment_method": "online"}, "no está habilitado"),
            ("promoción 2x1", [("taco", 3)], {"promo": True}, {"discount": "25.00", "total": "50.00"}),
        ]
        self.business.settings.delivery_payment_methods = ["cash"]
        for name, cart, overrides, expected in cases:
            with self.subTest(name):
                overrides = dict(overrides)
                promo = None
                if overrides.pop("promo", False):
                    promo = BusinessPromotion(business_id=self.business.id, product_id=self.taco.id, **promo_kwargs)
                    db.session.add(promo)
                    db.session.commit()
                lines = [{"product_id": getattr(self, key).id, "quantity": qty} for key, qty in cart]
                try:
                    if isinstance(expected, str):
                        with self.assertRaises(OrderValidationError) as raised:
                            quote_voice_order(business=self.business, cart=lines, checkout=self.checkout(**overrides))
                        self.assertIn(expected, str(raised.exception))
                    else:
                        quote = quote_voice_order(business=self.business, cart=lines, checkout=self.checkout(**overrides))
                        for field, value in expected.items():
                            self.assertEqual(quote[field], value, field)
                finally:
                    if promo:
                        db.session.delete(promo)
                        db.session.commit()


class PromotionTests(DbTestCase):
    def promo(self, promotion_type, value=0, **extra):
        promo = BusinessPromotion(business_id=self.business.id, name=promotion_type, text=promotion_type,
                                  promotion_type=promotion_type, value=Decimal(value), **extra)
        db.session.add(promo)
        db.session.commit()
        return promo

    def items(self, qty=3):
        return [{"product_id": self.taco.id, "category_id": self.category.id, "unit_price": "25.00", "quantity": qty}]

    def test_best_promotion_wins(self):
        self.promo("percentage", 10)
        second_half = self.promo("second_half")
        promo, discount = calculate_best_promotion(self.business, self.items(4), NOW)
        self.assertEqual((promo.id, discount), (second_half.id, Decimal("25.00")))

    def test_scope_and_days(self):
        self.promo("two_for_one", scope_type="product", product_id=self.soda.id)
        self.promo("percentage", 50, days_of_week=[3])  # Thursdays only; NOW is Monday
        self.assertEqual(calculate_best_promotion(self.business, self.items(), NOW), (None, Decimal("0.00")))

    def test_expired_promotion_is_ignored(self):
        self.promo("percentage", 20, ends_at=NOW - timedelta(days=1))
        self.assertEqual(calculate_best_promotion(self.business, self.items(), NOW)[1], Decimal("0.00"))


class ModifierValidationTests(DbTestCase):
    def test_shared_validation(self):
        size = ProductModifier(product_id=self.taco.id, name="Grande", group_name="Tamaño", action="choice", price=Decimal("10"), is_required=True)
        small = ProductModifier(product_id=self.taco.id, name="Chico", group_name="Tamaño", action="choice", is_required=True)
        db.session.add_all([size, small])
        db.session.commit()
        with self.assertRaises(OrderValidationError):
            validate_modifiers(self.taco, [])
        with self.assertRaises(OrderValidationError):
            validate_modifiers(self.taco, [size.id, small.id])
        with self.assertRaises(OrderValidationError):
            validate_modifiers(self.taco, [size.id, size.id])
        ids, modifiers, total = validate_modifiers(self.taco, [size.id])
        self.assertEqual((ids, modifiers[0]["price"], total), ([size.id], "10.00", Decimal("10.00")))


class ScheduleTests(DbTestCase):
    def hours(self, **days):
        for day, value in days.items():
            index = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].index(day)
            if value is None:
                db.session.add(BusinessHour(business_id=self.business.id, day_of_week=index, is_closed=True))
            else:
                db.session.add(BusinessHour(business_id=self.business.id, day_of_week=index, open_time=time(*value[0]), close_time=time(*value[1])))
        db.session.commit()

    def at(self, local_hour, minute=0, day_offset=0):
        # NOW is Monday 13:30 local; build another local time on Monday (+offset days).
        return NOW.replace(hour=(local_hour + 8) % 24, minute=minute) + timedelta(days=day_offset + (1 if local_hour + 8 >= 24 else 0))

    def test_no_hours_never_blocks(self):
        status = business_open_status(self.business, NOW)
        self.assertEqual((status["status"], status["open"]), ("unconfigured", True))
        self.assertEqual(week_hours_text(self.business), "sin horario configurado")

    def test_open_and_closed(self):
        self.hours(mon=((9, 0), (18, 0)), tue=((9, 0), (18, 0)), sun=None)
        self.assertEqual(business_open_status(self.business, self.at(13))["status"], "open")
        self.assertEqual(business_open_status(self.business, self.at(19))["status"], "closed")
        self.assertEqual(business_open_status(self.business, self.at(10, day_offset=6))["status"], "closed")
        self.assertEqual(business_open_status(self.business, self.at(10, day_offset=2))["status"], "unconfigured")

    def test_after_midnight_window(self):
        self.hours(mon=((18, 0), (2, 0)), tue=None)
        self.assertEqual(business_open_status(self.business, self.at(23))["status"], "open")
        self.assertEqual(business_open_status(self.business, self.at(1, day_offset=1))["status"], "open")
        self.assertEqual(business_open_status(self.business, self.at(3, day_offset=1))["status"], "closed")

    def test_week_text_groups_days(self):
        self.hours(mon=((9, 0), (18, 0)), tue=((9, 0), (18, 0)), wed=((9, 0), (18, 0)), sat=None, sun=None)
        self.assertEqual(
            week_hours_text(self.business),
            "lunes a miércoles 09:00 a 18:00; jueves a viernes sin horario configurado; sábado a domingo cerrado",
        )

    def test_voice_quote_rejects_when_closed(self):
        self.hours(**{day: None for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")})
        self.business.bot_config = BotConfig(after_hours_message="Abrimos mañana a las 9.")
        db.session.commit()
        tools = voice_tools(self.business)
        tools.session.cart = [{"line_id": "a", "product_id": self.taco.id, "quantity": 1}]
        result = tools.execute("quote_order", self.checkout())
        self.assertTrue(result["closed"])
        self.assertEqual(result["message"], "Abrimos mañana a las 9.")


def voice_tools(business, phone="+526861112233"):
    session = CallSession(call_sid="CA1", stream_sid="MZ1", tenant_id=business.id, call_log_id=1, caller_phone=phone, to_number="")
    call_log = SimpleNamespace(id=1, session_state=None, transfer_requested=False, draft_cart=None, transcript="", phone_number=phone)
    return OrderTools(session=session, business=business, call_log=call_log, twilio_adapter=None)


class StockTests(DbTestCase):
    def setUp(self):
        super().setUp()
        self.tortilla = InventoryItem(business_id=self.business.id, name="Tortilla", quantity=Decimal("3"))
        db.session.add(self.tortilla)
        db.session.flush()
        db.session.add(ProductIngredient(product_id=self.taco.id, inventory_item_id=self.tortilla.id, quantity=Decimal("1")))
        db.session.commit()

    def test_quote_blocks_without_stock_and_counts_new_orders(self):
        quote_voice_order(business=self.business, cart=[{"product_id": self.taco.id, "quantity": 3}], checkout=self.checkout())
        self.order([self.taco], status=OrderStatus.NEW)
        self.assertEqual(cart_stock_shortages(self.business.id, [{"product_id": self.taco.id, "quantity": 3}]), ["Taco de asada"])
        with self.assertRaises(OrderValidationError):
            quote_voice_order(business=self.business, cart=[{"product_id": self.taco.id, "quantity": 3}], checkout=self.checkout())

    def test_auto_sold_out_and_restock(self):
        self.tortilla.quantity = Decimal("0")
        refresh_auto_sold_out(self.business.id, [self.tortilla.id])
        self.assertEqual((self.taco.is_active, self.taco.is_sold_out, self.taco.auto_sold_out), (False, True, True))
        self.tortilla.quantity = Decimal("10")
        refresh_auto_sold_out(self.business.id, [self.tortilla.id])
        self.assertEqual((self.taco.is_active, self.taco.is_sold_out, self.taco.auto_sold_out), (True, False, False))

    def test_manual_sold_out_is_not_reactivated(self):
        self.taco.is_active, self.taco.is_sold_out = False, True
        refresh_auto_sold_out(self.business.id, [self.tortilla.id])
        self.assertEqual((self.taco.is_active, self.taco.is_sold_out), (False, True))


class EstimateAndStatusTests(DbTestCase):
    def test_estimate_adds_load_and_busy(self):
        self.order([self.taco], status=OrderStatus.PREPARING)
        self.order([self.taco], status=OrderStatus.DELIVERED)
        self.assertEqual(estimate_ready_minutes(self.business)["minutes"], 20 + MINUTES_PER_OPEN_ORDER)
        self.business.settings.busy_until = datetime.now(timezone.utc) + timedelta(minutes=30)
        self.business.settings.busy_extra_minutes = 15
        estimate = estimate_ready_minutes(self.business)
        self.assertEqual((estimate["minutes"], estimate["busy"]), (20 + MINUTES_PER_OPEN_ORDER + 15, True))
        self.business.settings.busy_until = datetime.now(timezone.utc) - timedelta(minutes=1)
        self.assertFalse(estimate_ready_minutes(self.business)["busy"])

    def test_estimate_unknown_without_prep_time(self):
        self.business.settings.estimated_prep_time_minutes = None
        self.assertIsNone(estimate_ready_minutes(self.business)["minutes"])

    def test_caller_order_status(self):
        self.assertIsNone(caller_order_status(self.business, "+526861112233"))
        quote = quote_voice_order(business=self.business, cart=[{"product_id": self.taco.id, "quantity": 2}], checkout=self.checkout())
        order = create_order_from_quote(business=self.business, quote=quote, phone_number="+526861112233", source="voice")
        db.session.commit()
        self.assertEqual(order.estimated_minutes, 20)
        status = voice_tools(self.business).execute("get_my_order_status", {})
        self.assertEqual((status["found"], status["status"], status["ready_in_minutes"]), (True, "new", 20))
        self.assertFalse(voice_tools(self.business, phone="+526869999999").execute("get_my_order_status", {})["found"])


class UpsellTests(DbTestCase):
    def test_most_ordered_companion_is_offered_once_and_marked(self):
        for _ in range(3):
            self.order([self.taco, self.fries])
        self.order([self.taco, self.soda])
        self.order([self.taco, self.soda], status=OrderStatus.CANCELLED)
        self.order([self.taco, self.soda], created_at=datetime.now(timezone.utc) - timedelta(weeks=9))
        self.assertEqual(suggest_upsell(self.business, [self.taco.id])["id"], self.fries.id)

        tools = voice_tools(self.business)
        tools.execute("cart", {"action": "add", "id": self.taco.id, "qty": 1})
        first = tools.execute("quote_order", self.checkout())
        self.assertEqual(first["suggestion"]["name"], "Papas")
        tools.execute("cart", {"action": "add", "id": self.fries.id, "qty": 1})
        second = tools.execute("quote_order", self.checkout())
        self.assertNotIn("suggestion", second)
        self.assertEqual([item["is_upsell"] for item in second["items"]], [False, True])
        order = create_order_from_quote(business=self.business, quote=second, phone_number="+52686", source="voice")
        self.assertEqual(sorted(item.is_upsell for item in order.items), [False, True])

    def test_voice_rejects_online_payment(self):
        tools = voice_tools(self.business)
        tools.execute("cart", {"action": "add", "id": self.taco.id, "qty": 1})
        self.assertFalse(tools.execute("quote_order", self.checkout(payment_method="online"))["ok"])


class PromptSnapshotTests(DbTestCase):
    """Set UPDATE_SNAPSHOTS=1 to rewrite tests/snapshots after an intended prompt change."""

    def check(self, name):
        prompt = build_gemini_system_prompt(self.business, now=NOW)
        path = SNAPSHOTS / f"{name}.txt"
        if os.getenv("UPDATE_SNAPSHOTS") or not path.exists():
            path.parent.mkdir(exist_ok=True)
            path.write_text(prompt + "\n", encoding="utf-8")
        self.assertEqual(prompt + "\n", path.read_text(encoding="utf-8"))

    def test_taqueria_pickup_only_no_hours(self):
        self.business.settings.delivery_enabled = False
        db.session.commit()
        self.check("taqueria_pickup")

    def test_pizzeria_delivery_with_hours(self):
        self.business.name = "Pizzas Don Beto"
        self.business.human_transfer_number = "+526861234567"
        self.business.settings.voice_address_mode = "candidate"
        self.business.settings.voice_menu_v2_enabled = True
        self.business.settings.delivery_payment_methods = ["cash"]
        self.business.bot_config = BotConfig(after_hours_message="Abrimos a la 1.", special_instructions="Las pizzas tardan 30 min.")
        for day in range(7):
            db.session.add(BusinessHour(business_id=self.business.id, day_of_week=day, open_time=time(13), close_time=time(23)))
        db.session.commit()
        self.check("pizzeria_delivery")

    def test_cafe_card_only_closed_sunday(self):
        self.business.name = "Café La Esquina"
        self.business.settings.accept_cash = False
        self.business.settings.accept_online = True
        self.business.settings.delivery_enabled = False
        for day in range(6):
            db.session.add(BusinessHour(business_id=self.business.id, day_of_week=day, open_time=time(7), close_time=time(14)))
        db.session.add(BusinessHour(business_id=self.business.id, day_of_week=6, is_closed=True))
        db.session.commit()
        self.check("cafe_card_only")


if __name__ == "__main__":
    unittest.main()
