import unittest
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from app.services.owner_panel import (
    cash_report,
    draft_cart_items,
    draft_cart_total,
    local_day_bounds,
    make_driver_token,
    verify_driver_token,
)


def _order(total, payment="cash", source="voice", status="delivered", driver=None, phone=None, change_for=None, order_id=1):
    return SimpleNamespace(
        id=order_id,
        total=Decimal(str(total)),
        payment_method=payment,
        source=source,
        status=status,
        driver_name=driver,
        driver_phone=phone,
        cash_change_for=None if change_for is None else Decimal(str(change_for)),
    )


class CashReportTests(unittest.TestCase):
    def test_groups_by_payment_channel_and_driver(self):
        report = cash_report([
            _order(150, driver="Luis", phone="686", change_for=200),
            _order(100, payment="card", source="pos"),
            _order(80, source="kiosk", driver="Luis", phone="686", status="out_for_delivery"),
            _order(300, payment="online", source="didi"),
            _order(999, status="cancelled"),
        ], commissions={"didi": 25})
        self.assertEqual(report["orders"], 4)
        self.assertEqual(report["cancelled"], 1)
        self.assertEqual(report["total"], 630.0)
        self.assertEqual({row["key"]: row["total"] for row in report["by_payment"]}, {"card": 100.0, "cash": 230.0, "online": 300.0})
        channels = {row["key"]: row for row in report["by_channel"]}
        self.assertEqual(channels["pos"]["count"], 2)
        self.assertEqual(channels["didi"]["commission"], 75.0)
        self.assertEqual(channels["didi"]["net"], 225.0)
        self.assertNotIn("commission", channels["voice"])
        luis = report["by_driver"][0]
        self.assertEqual((luis["name"], luis["count"], luis["cash_expected"], luis["change_to_carry"], luis["pending"]), ("Luis", 2, 230.0, 50.0, 1))

    def test_empty_day(self):
        report = cash_report([])
        self.assertEqual((report["orders"], report["total"], report["by_driver"]), (0, 0.0, []))


class DayBoundsTests(unittest.TestCase):
    def test_local_day_in_utc(self):
        start, end, day = local_day_bounds("America/Tijuana", "2026-12-01")
        self.assertEqual(start, datetime(2026, 12, 1, 8, tzinfo=timezone.utc))
        self.assertEqual(end, datetime(2026, 12, 2, 8, tzinfo=timezone.utc))
        self.assertEqual(day.isoformat(), "2026-12-01")

    def test_today_uses_business_zone(self):
        # 03:00 UTC on Dec 2 is still Dec 1 in Tijuana.
        _, _, day = local_day_bounds("America/Tijuana", now=datetime(2026, 12, 2, 3, tzinfo=timezone.utc))
        self.assertEqual(day.isoformat(), "2026-12-01")

    def test_bad_zone_falls_back(self):
        start, _, _ = local_day_bounds("Nope/Nowhere", "2026-12-01")
        self.assertEqual(start.hour, 8)


class DriverTokenTests(unittest.TestCase):
    key = "secret"

    def test_round_trip_and_reassign(self):
        order = _order(100, driver="Ana", phone="686", order_id=9)
        token = make_driver_token(order, self.key)
        self.assertIs(verify_driver_token(token, self.key, {9: order}.get), order)
        order.driver_name = "Pedro"
        self.assertIsNone(verify_driver_token(token, self.key, {9: order}.get))

    def test_rejects_bad_tokens(self):
        order = _order(100, driver="Ana", order_id=9)
        token = make_driver_token(order, self.key)
        self.assertIsNone(verify_driver_token(token, "other", {9: order}.get))
        self.assertIsNone(verify_driver_token(token + "x", self.key, {9: order}.get))
        self.assertIsNone(verify_driver_token(None, self.key, {9: order}.get))
        order.driver_name = None
        self.assertIsNone(verify_driver_token(token, self.key, {9: order}.get))


class DraftCartTests(unittest.TestCase):
    def test_total_prefers_quote(self):
        cart = {"items": [{"line_total": "50"}], "quote": {"total": "65.5"}}
        self.assertEqual(draft_cart_total(cart), 65.5)

    def test_total_from_lines_and_empty(self):
        self.assertEqual(draft_cart_total({"items": [{"line_total": "50"}, {"line_total": 20}]}), 70.0)
        self.assertEqual(draft_cart_items({}), [])
        self.assertEqual(draft_cart_items(None), [])
        self.assertEqual(draft_cart_items({"items": "x"}), [])


if __name__ == "__main__":
    unittest.main()
