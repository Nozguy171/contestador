import io
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from flask_jwt_extended import create_access_token

from app import create_app
from app.extensions import db
from app.models import (
    AdminAccessLog,
    Business,
    BusinessInvoice,
    BusinessSetting,
    BusinessUser,
    CallLog,
    CallLogErrorFlag,
    CallLogToolCall,
    Category,
    Product,
    User,
)
from app.models.enums import BusinessRole, CallStatus
from app.services import billing, gemini_text, platform_ops
from app.services.business_templates import apply_template

ADMIN = "admin@example.com"


class DbCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.app.config.update(PLATFORM_ADMIN_EMAILS=[ADMIN], DEMO_TWILIO_NUMBER="+15550000000", TWILIO_NUMBER_MONTHLY_USD=1.0)
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()
        self.admin = self._user(ADMIN)
        self.owner = self._user("owner@example.com")
        self.business = Business(name="Tacos Uno", twilio_phone_number="+15551110000", created_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
        self.business.settings = BusinessSetting()
        db.session.add(self.business)
        db.session.flush()
        db.session.add(BusinessUser(business_id=self.business.id, user_id=self.owner.id, role=BusinessRole.OWNER))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _user(self, email):
        user = User(name=email, email=email, is_active=True)
        user.set_password("password-123")
        db.session.add(user)
        db.session.commit()
        return user

    def _headers(self, user, business_id=None):
        headers = {"Authorization": f"Bearer {create_access_token(identity=str(user.id))}"}
        if business_id:
            headers["X-Business-Id"] = str(business_id)
        return headers

    def _call(self, start, **fields):
        call = CallLog(
            business_id=self.business.id,
            phone_number=fields.pop("phone", "+5216860000000"),
            start_time=start,
            status=fields.pop("status", CallStatus.COMPLETED),
            gemini_cost_usd=Decimal("0.10"),
            twilio_cost_usd=Decimal("0.10"),
            duration_seconds=60,
            draft_cart={},
            voice_metrics={},
            **fields,
        )
        db.session.add(call)
        db.session.commit()
        return call


class MonthCloseTests(DbCase):
    def test_close_freezes_price_and_rate(self):
        self._call(datetime(2026, 10, 15, 20, tzinfo=timezone.utc))
        billing.save_exchange_rate("2026-10", 20, "manual")
        with patch.object(billing, "current_month", return_value="2026-11"):
            invoices = billing.close_month()
        self.assertEqual(len(invoices), 1)
        invoice = invoices[0]
        self.assertEqual(invoice.month, "2026-10")
        # 0.20 USD × 20 × 1.5 markup = 6 MXN of usage, plus the 500 base.
        self.assertEqual(invoice.usage_mxn, Decimal("6.00"))
        self.assertEqual(invoice.total_mxn, Decimal("506.00"))
        # Provider cost includes the 1 USD number rent: (0.20 + 1) × 20.
        self.assertEqual(invoice.provider_mxn, Decimal("24.00"))
        self.assertEqual(invoice.due_on, date(2026, 11, 1))
        with patch.object(billing, "current_month", return_value="2026-11"):
            self.assertEqual(billing.close_month(), [])  # idempotent

        self.business.pricing_base_mxn = Decimal("900")
        db.session.commit()
        response = self.client.get("/api/v1/usage?month=2026-10", headers=self._headers(self.owner, self.business.id))
        data = response.get_json()["data"]
        self.assertEqual(data["total_mxn"], 506.0)
        self.assertEqual(data["invoice"]["status"], "pending")
        self.assertEqual(data["balance_mxn"], 506.0)

    def test_current_month_cannot_close(self):
        with self.assertRaises(ValueError):
            billing.close_month(billing.current_month())

    def test_dunning_blocks_and_payment_unblocks(self):
        invoice = BusinessInvoice(
            business_id=self.business.id, month="2026-10", base_mxn=500, usage_mxn=0, total_mxn=500,
            usd_mxn=18.5, markup=1.5, due_on=date(2026, 11, 1),
        )
        db.session.add(invoice)
        db.session.commit()
        self.assertEqual(billing.run_dunning(10, today=date(2026, 11, 11)), [])
        self.assertEqual(len(billing.run_dunning(10, today=date(2026, 11, 12))), 1)
        self.assertTrue(self.business.is_blocked)
        self.assertEqual(billing.days_overdue(invoice, date(2026, 11, 12)), 11)

        response = self.client.post(f"/api/v1/admin/invoices/{invoice.id}/pay", json={"method": "transferencia"}, headers=self._headers(self.admin))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(invoice.status, "paid")
        self.assertFalse(self.business.is_blocked)

    def test_manual_block_survives_payment(self):
        invoice = BusinessInvoice(
            business_id=self.business.id, month="2026-10", base_mxn=500, usage_mxn=0, total_mxn=500,
            usd_mxn=18.5, markup=1.5, due_on=date(2026, 11, 1),
        )
        self.business.is_blocked = True
        self.business.blocked_message = "Otro motivo"
        db.session.add(invoice)
        db.session.commit()
        billing.mark_invoice_paid(invoice, None, None)
        self.assertTrue(self.business.is_blocked)


class ExchangeRateTests(DbCase):
    def test_falls_back_to_previous_month_then_config(self):
        self.assertEqual(billing.rate_for_month("2026-10"), Decimal("18.5"))
        billing.save_exchange_rate("2026-09", 17.5, "manual")
        self.assertEqual(billing.rate_for_month("2026-10"), Decimal("17.5"))

    def test_banxico_average_skips_missing(self):
        body = {"bmx": {"series": [{"datos": [{"fecha": "01/10/2026", "dato": "18.0000"}, {"dato": "N/E"}, {"dato": "19.0000"}]}]}}

        class Response(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["token"] = request.get_header("Bmx-token")
            return Response(json.dumps(body).encode())

        self.assertEqual(billing.fetch_banxico_fix("2026-10", "tok", opener=opener), Decimal("18.5000"))
        self.assertIn("2026-10-01/2026-10-31", captured["url"])
        self.assertEqual(captured["token"], "tok")


class ImpersonationTests(DbCase):
    def test_admin_enters_without_membership(self):
        response = self.client.get("/api/v1/usage", headers=self._headers(self.admin, self.business.id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(BusinessUser.query.filter_by(user_id=self.admin.id).count(), 0)

        response = self.client.post(f"/api/v1/admin/businesses/{self.business.id}/impersonate", headers=self._headers(self.admin))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AdminAccessLog.query.filter_by(business_id=self.business.id).count(), 1)

    def test_other_users_still_forbidden(self):
        stranger = self._user("stranger@example.com")
        response = self.client.get("/api/v1/usage", headers=self._headers(stranger, self.business.id))
        self.assertEqual(response.status_code, 403)


class NumberTests(DbCase):
    def test_client_cannot_change_twilio_number(self):
        response = self.client.put(
            "/api/v1/businesses/current",
            json={"twilio_phone_number": "+15559999999", "name": "Nuevo"},
            headers=self._headers(self.owner, self.business.id),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.business.twilio_phone_number, "+15551110000")
        self.assertEqual(self.business.name, "Nuevo")

    def test_demo_number_moves_between_businesses(self):
        other = Business(name="Prospecto", twilio_phone_number="+15550000000")
        target = Business(name="Nuevo")
        db.session.add_all([other, target])
        db.session.commit()
        response = self.client.post(f"/api/v1/admin/businesses/{target.id}/demo-number", headers=self._headers(self.admin))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(target.twilio_phone_number, "+15550000000")
        self.assertIsNone(other.twilio_phone_number)

    def test_buy_requires_confirmation_and_uses_webhooks(self):
        target = Business(name="Nuevo")
        db.session.add(target)
        db.session.commit()
        url = f"/api/v1/admin/businesses/{target.id}/twilio-number/buy"
        self.assertEqual(self.client.post(url, json={"phone_number": "+15552223333"}, headers=self._headers(self.admin)).status_code, 400)
        with patch("app.services.twilio_numbers.Client") as client_cls:
            client_cls.return_value.incoming_phone_numbers.create.return_value = SimpleNamespace(phone_number="+15552223333")
            response = self.client.post(url, json={"phone_number": "+15552223333", "confirm": True}, headers=self._headers(self.admin))
        self.assertEqual(response.status_code, 201)
        kwargs = client_cls.return_value.incoming_phone_numbers.create.call_args.kwargs
        self.assertEqual(kwargs["voice_url"], "https://voice.example.test/voice/incoming")
        self.assertTrue(kwargs["status_callback"].endswith("/api/v1/voice/twilio/status"))
        self.assertEqual(target.twilio_phone_number, "+15552223333")

    def test_release_clears_number(self):
        with patch("app.services.twilio_numbers.Client") as client_cls:
            client_cls.return_value.incoming_phone_numbers.list.return_value = [SimpleNamespace(sid="PN1")]
            response = self.client.post(
                f"/api/v1/admin/businesses/{self.business.id}/twilio-number/release", json={"confirm": True}, headers=self._headers(self.admin)
            )
        self.assertEqual(response.status_code, 200)
        client_cls.return_value.incoming_phone_numbers.assert_called_with("PN1")
        self.assertIsNone(self.business.twilio_phone_number)


class ContentTests(DbCase):
    def test_template_copies_menu_once(self):
        apply_template(self.business, "pizzeria")
        db.session.commit()
        self.assertEqual(Product.query.filter_by(business_id=self.business.id).count(), 4)
        self.assertTrue(self.business.bot_config.special_instructions)
        self.assertEqual(len(self.business.hours), 7)
        with self.assertRaises(ValueError):
            apply_template(self.business, "pizzeria")

    def test_menu_import_preview_and_apply(self):
        raw = {"categories": [{"name": "Tacos", "products": [
            {"name": "Pastor", "price": "$25", "aliases": ["taco de pastor", "Pastor", ""], "modifiers": [{"group": "Tortilla", "name": "Harina", "price": 5}]},
            {"name": ""}]}]}
        with patch.object(gemini_text, "generate_json", return_value=raw) as gen:
            response = self.client.post(
                f"/api/v1/admin/businesses/{self.business.id}/menu-import",
                data={"files": [(io.BytesIO(b"img1"), "frente.png", "image/png"), (io.BytesIO(b"img2"), "atras.png", "image/png")]},
                headers=self._headers(self.admin),
            )
        self.assertEqual(len(gen.call_args[0][0]), 3)  # las dos fotos y el prompt en una sola petición
        menu = response.get_json()["data"]
        self.assertEqual(menu["categories"][0]["products"], [{"name": "Pastor", "description": "", "price": 25.0, "aliases": ["taco de pastor"], "exists": False,
                                                              "modifiers": [{"group": "Tortilla", "name": "Harina", "price": 5.0}]}])
        response = self.client.post(f"/api/v1/admin/businesses/{self.business.id}/menu-import/apply", json=menu, headers=self._headers(self.admin))
        self.assertEqual(response.get_json()["data"], {"categories": 1, "products": 1, "skipped": 0})
        self.assertEqual(Product.query.filter_by(business_id=self.business.id).one().aliases, ["taco de pastor"])
        # importar otra vez no duplica: el producto ya existe (por nombre o alias)
        again = {"categories": [{"name": "Tacos", "products": [{"name": "taco de PASTOR", "price": 25}, {"name": "Suadero", "price": 25}, {"name": "Suadero", "price": 25}]}]}
        response = self.client.post(f"/api/v1/admin/businesses/{self.business.id}/menu-import/apply", json=again, headers=self._headers(self.admin))
        self.assertEqual(response.get_json()["data"], {"categories": 0, "products": 1, "skipped": 2})
        self.assertEqual([c.name for c in Category.query.filter_by(business_id=self.business.id)], ["Tacos"])

    def test_owner_menu_import(self):
        from app.utils import rate_limit

        rate_limit.reset("menu_import", str(self.business.id))
        raw = {"categories": [{"name": "Bebidas", "products": [{"name": "Horchata", "price": 30}]}]}
        url = "/api/v1/menu/import"
        headers = self._headers(self.owner, self.business.id)
        files = lambda: {"files": [(io.BytesIO(b"img"), "menu.jpg", "image/jpeg")]}
        with patch.object(gemini_text, "generate_json", return_value=raw):
            menu = self.client.post(url, data=files(), headers=headers).get_json()["data"]
            self.assertEqual(menu["categories"][0]["products"][0]["name"], "Horchata")
            bad = self.client.post(url, data={"files": [(io.BytesIO(b"x"), "a.gif", "image/gif")]}, headers=headers)
            self.assertEqual(bad.status_code, 400)
            created = self.client.post(url + "/apply", json=menu, headers=headers).get_json()["data"]
            self.assertEqual(created["products"], 1)
            for _ in range(20):
                last = self.client.post(url, data=files(), headers=headers)
        self.assertEqual(last.status_code, 429)
        rate_limit.reset("menu_import", str(self.business.id))

    def test_prompt_edit(self):
        response = self.client.put(
            f"/api/v1/admin/businesses/{self.business.id}/prompt", json={"special_instructions": "Nunca ofrezcas envío gratis."}, headers=self._headers(self.admin)
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Nunca ofrezcas envío gratis.", response.get_json()["data"]["prompt"])

    def test_admin_detail_includes_readiness_and_gaps(self):
        call = self._call(datetime.now(timezone.utc) - timedelta(hours=1))
        db.session.add(CallLogToolCall(call_log_id=call.id, tool_name="search_menu", payload={"arguments": {"query": "Birria"}, "response": {"ok": True, "items": [], "not_found": "Birria"}}))
        db.session.commit()
        data = self.client.get(f"/api/v1/admin/businesses/{self.business.id}", headers=self._headers(self.admin)).get_json()["data"]
        self.assertEqual(data["menu_gaps"]["missing"], [{"text": "birria", "count": 1}])
        ready = {item["key"]: item["ok"] for item in data["readiness"]}
        self.assertTrue(ready["number"] and ready["first_call"] and ready["password"])
        self.assertFalse(ready["products"])


class AdminEndpointsSmokeTests(DbCase):
    def test_list_inbox_alerts_receivables(self):
        call = self._call(datetime.now(timezone.utc) - timedelta(minutes=5), status=CallStatus.DROPPED)
        db.session.add(CallLogErrorFlag(call_log_id=call.id, flag="rejected:voice_disabled"))
        db.session.commit()
        headers = self._headers(self.admin)
        listing = self.client.get("/api/v1/admin/businesses", headers=headers).get_json()["data"]
        self.assertEqual(listing["businesses"][0]["health"]["rejected"], 1)
        self.assertIn("owed_mxn", listing["totals"])
        inbox = self.client.get("/api/v1/admin/calls/problems", headers=headers).get_json()["data"]["items"]
        self.assertEqual(inbox[0]["reasons"], ["status", "rejected"])
        self.assertEqual(self.client.get(f"/api/v1/admin/calls/{call.id}", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/alerts", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/receivables", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/admin/businesses", headers=self._headers(self.owner)).status_code, 403)


class NoOrderClassificationTests(DbCase):
    def test_classifies_and_never_overrides_an_order(self):
        call = self._call(datetime.now(timezone.utc), transcript="Cliente: ¿Llegan a Valle Verde?\nAsistente: No llegamos.")
        with patch.object(gemini_text, "generate_json", return_value={"reason": "out_of_zone", "confidence": 0.9, "note": "Colonia fuera de cobertura"}):
            gemini_text.classify_no_order(call.id)
        self.assertEqual(call.ai_summary, "Sin pedido: Fuera de zona. Colonia fuera de cobertura")
        self.assertEqual(call.confidence, Decimal("0.90"))

        ordered = self._call(datetime.now(timezone.utc), transcript="x", resulted_in_order=True, ai_summary="Pedido")
        with patch.object(gemini_text, "generate_json") as generate:
            gemini_text.classify_no_order(ordered.id)
        generate.assert_not_called()

    def test_schedule_swallows_errors(self):
        with patch("app.services.gemini_text.threading.Thread", side_effect=RuntimeError("boom")):
            gemini_text.schedule_no_order_classification(self.app, 1)
        gemini_text.schedule_no_order_classification(self.app, None)


def _fake_call(**fields):
    base = dict(
        id=1, business_id=1, phone_number="+1", status=CallStatus.COMPLETED, transfer_requested=False,
        duration_seconds=60, resulted_in_order=True, error_flags=[], start_time=datetime(2026, 11, 3, 20, tzinfo=timezone.utc),
        end_time=None, gemini_cost_usd=Decimal("0.1"), twilio_cost_usd=Decimal("0.1"),
    )
    base.update(fields)
    return SimpleNamespace(**base)


class PlatformOpsTests(unittest.TestCase):
    def test_problem_reasons(self):
        call = _fake_call(
            status=CallStatus.DROPPED, transfer_requested=True, duration_seconds=200, resulted_in_order=False,
            error_flags=[SimpleNamespace(flag="rejected:voice_disabled"), SimpleNamespace(flag="silence_timeout")],
        )
        self.assertEqual(platform_ops.problem_reasons(call), ["status", "rejected", "silence_timeout", "transfer", "long_no_order"])
        self.assertEqual(platform_ops.problem_reasons(_fake_call()), [])

    def test_health_levels(self):
        good = [_fake_call() for _ in range(10)]
        self.assertEqual(platform_ops.health(good, 10, True)["level"], "green")
        self.assertEqual(platform_ops.health(good, 10, False)["level"], "red")
        dropping = platform_ops.health(good[:3], 20, True)
        self.assertIn("Caen las llamadas", dropping["signals"])

    def test_overlapping_calls(self):
        t = datetime(2026, 11, 3, 20, tzinfo=timezone.utc)
        calls = [
            _fake_call(start_time=t, duration_seconds=120),
            _fake_call(start_time=t + timedelta(seconds=60), duration_seconds=30),
            _fake_call(start_time=t + timedelta(seconds=300), duration_seconds=30),
        ]
        self.assertEqual(platform_ops.overlapping_calls(calls), 2)

    def test_return_report(self):
        orders = [
            SimpleNamespace(status="new", source="voice", total=Decimal("200"), items=[SimpleNamespace(is_upsell=True, line_total=Decimal("30")), SimpleNamespace(line_total=Decimal("170"))]),
            SimpleNamespace(status="cancelled", source="voice", total=Decimal("999"), items=[]),
            SimpleNamespace(status="new", source="pos", total=Decimal("50"), items=[]),
        ]
        report = platform_ops.return_report(orders, [], 25)
        self.assertEqual((report["voice_sales_mxn"], report["voice_orders"], report["upsell_mxn"], report["app_savings_mxn"]), (200.0, 1, 30.0, 50.0))

    def test_commission_from_channel_settings(self):
        self.assertEqual(platform_ops.commission_pct(SimpleNamespace(channel_commissions={"didi": 25, "rappi": 30}), 10), 30.0)
        self.assertEqual(platform_ops.commission_pct(None, 10), 10)

    def test_alerts(self):
        now = datetime.now(timezone.utc)
        calls = [_fake_call(start_time=now - timedelta(days=day)) for day in range(3, 10)]
        calls += [_fake_call(start_time=now, gemini_cost_usd=Decimal("5"), twilio_cost_usd=Decimal("0"))]
        alerts = platform_ops.cost_alerts(calls, usd_mxn=18.5)
        self.assertEqual(len(alerts), 1)
        repeated = [_fake_call(start_time=now, phone_number="+52") for _ in range(4)]
        self.assertEqual(platform_ops.repeat_caller_alerts(repeated, 3)[0]["calls"], 4)
        self.assertEqual(platform_ops.repeat_caller_alerts(repeated, 4), [])
        flagged = _fake_call(error_flags=[SimpleNamespace(flag="max_call_duration")])
        self.assertEqual(len(platform_ops.max_duration_alerts([flagged, _fake_call()])), 1)

    def test_menu_gaps_groups_errors(self):
        rows = [
            SimpleNamespace(tool_name="unavailable_item", payload={"arguments": {"action": "mark", "query": "Birria "}, "response": {"ok": True}}),
            SimpleNamespace(tool_name="search_menu", payload={"arguments": {"query": "birria"}, "response": {"ok": True, "items": []}}),
            SimpleNamespace(tool_name="cart", payload={"arguments": {}, "response": {"ok": False, "error": "Producto agotado"}}),
            SimpleNamespace(tool_name="cart", payload={"arguments": {}, "response": {"ok": False, "error": "Producto agotado"}}),
        ]
        gaps = platform_ops.menu_gaps(rows)
        self.assertEqual(gaps["missing"], [{"text": "birria", "count": 2}])
        self.assertEqual(gaps["errors"], [{"tool": "cart", "message": "Producto agotado", "count": 2}])

    def test_number_rent_is_cost_not_markup(self):
        pricing = {"base_mxn": Decimal(500), "markup": Decimal(2), "uses_default": False}
        stats = billing.summarize_calls([], pricing, 20, number_usd=1)
        self.assertEqual((stats["provider_mxn"], stats["usage_mxn"], stats["charge_mxn"], stats["margin_mxn"]), (20.0, 0.0, 500.0, 480.0))


if __name__ == "__main__":
    unittest.main()
