import unittest
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from werkzeug.security import check_password_hash, generate_password_hash

from app.services.accounts import has_usable_password, make_setup_token, set_unusable_password, verify_setup_token
from app.services.billing import month_bounds, previous_months, pricing_for, summarize_calls
from app.utils.auth import is_platform_admin

CONFIG = {"BILLING_BASE_MXN": 500.0, "BILLING_MARKUP": 1.5, "BILLING_USD_MXN": 18.5}


def _call(gemini, twilio, seconds=60, day=3, order=False):
    return SimpleNamespace(
        gemini_cost_usd=None if gemini is None else Decimal(str(gemini)),
        twilio_cost_usd=None if twilio is None else Decimal(str(twilio)),
        duration_seconds=seconds,
        resulted_in_order=order,
        start_time=datetime(2026, 11, day, 18, tzinfo=timezone.utc),
    )


def _business(base=None, markup=None):
    return SimpleNamespace(pricing_base_mxn=base, pricing_markup=markup)


class SummarizeCallsTests(unittest.TestCase):
    def test_single_call_math(self):
        pricing = pricing_for(_business(), CONFIG)
        stats = summarize_calls([_call(0.0123, 0.0085, order=True)], pricing, 18.5)
        provider_mxn = 0.0208 * 18.5
        self.assertAlmostEqual(stats["provider_mxn"], round(provider_mxn, 2))
        self.assertAlmostEqual(stats["usage_mxn"], 0.58)
        self.assertAlmostEqual(stats["charge_mxn"], 500.58)
        self.assertAlmostEqual(stats["margin_mxn"], round(500 + provider_mxn * 1.5 - provider_mxn, 2))
        self.assertEqual(stats["calls"], 1)
        self.assertEqual(stats["orders"], 1)
        self.assertEqual(stats["minutes"], 1.0)
        self.assertEqual(stats["calls_without_cost"], 0)
        self.assertEqual(stats["daily"][0]["date"], "2026-11-03")
        self.assertAlmostEqual(stats["daily"][0]["charge_mxn"], 0.58)

    def test_missing_cost_counted_and_daily_grouped(self):
        pricing = pricing_for(_business(), CONFIG)
        stats = summarize_calls([_call(0.01, None, day=5), _call(0.01, 0.01, day=4), _call(None, 0.01, day=5)], pricing, 18.5)
        self.assertEqual(stats["calls_without_cost"], 2)
        self.assertEqual([row["date"] for row in stats["daily"]], ["2026-11-04", "2026-11-05"])
        self.assertEqual(stats["daily"][1]["calls"], 2)

    def test_no_calls_charges_only_base(self):
        stats = summarize_calls([], pricing_for(_business(), CONFIG), 18.5)
        self.assertEqual(stats["charge_mxn"], 500.0)
        self.assertEqual(stats["margin_mxn"], 500.0)
        self.assertEqual(stats["margin_pct"], 100.0)
        self.assertEqual(stats["cost_per_call_mxn"], 0.0)


class PricingTests(unittest.TestCase):
    def test_default_pricing(self):
        pricing = pricing_for(_business(), CONFIG)
        self.assertEqual(pricing["base_mxn"], Decimal("500.0"))
        self.assertEqual(pricing["markup"], Decimal("1.5"))
        self.assertTrue(pricing["uses_default"])

    def test_override_pricing(self):
        pricing = pricing_for(_business(Decimal("300"), Decimal("2")), CONFIG)
        self.assertFalse(pricing["uses_default"])
        stats = summarize_calls([_call(0.0123, 0.0085)], pricing, 18.5)
        self.assertAlmostEqual(stats["usage_mxn"], 0.77)
        self.assertAlmostEqual(stats["charge_mxn"], 300.77)

    def test_partial_override_keeps_other_default(self):
        pricing = pricing_for(_business(None, Decimal("3")), CONFIG)
        self.assertEqual(pricing["base_mxn"], Decimal("500.0"))
        self.assertEqual(pricing["markup"], Decimal("3"))
        self.assertFalse(pricing["uses_default"])


class MonthTests(unittest.TestCase):
    def test_december_rolls_year(self):
        start, end, label = month_bounds("2026-12")
        self.assertEqual(label, "2026-12")
        # Cut at midnight Tijuana time (UTC-8 in winter), not UTC.
        self.assertEqual(end, datetime(2027, 1, 1, 8, tzinfo=timezone.utc))

    def test_invalid_month(self):
        with self.assertRaises(ValueError):
            month_bounds("2026-13")

    def test_previous_months_crosses_year(self):
        self.assertEqual(previous_months("2026-02", 3), ["2025-12", "2026-01", "2026-02"])


class PlatformAdminTests(unittest.TestCase):
    config = {"PLATFORM_ADMIN_EMAILS": ["admin@example.com"]}

    def test_case_insensitive(self):
        self.assertTrue(is_platform_admin(SimpleNamespace(email="Admin@Example.COM"), self.config))

    def test_other_user(self):
        self.assertFalse(is_platform_admin(SimpleNamespace(email="owner@example.com"), self.config))
        self.assertFalse(is_platform_admin(SimpleNamespace(email=None), self.config))
        self.assertFalse(is_platform_admin(None, self.config))



class SetupTokenTests(unittest.TestCase):
    key = "test-secret"

    def setUp(self):
        self.user = SimpleNamespace(id=7, is_active=True, password_hash=None)
        set_unusable_password(self.user)
        self.users = {7: self.user}

    def _verify(self, token, **kwargs):
        return verify_setup_token(token, secret_key=self.key, load_user=self.users.get, **kwargs)

    def test_unusable_password_never_matches(self):
        self.assertFalse(has_usable_password(self.user))
        self.assertFalse(check_password_hash(self.user.password_hash, ""))
        self.assertFalse(check_password_hash(self.user.password_hash, self.user.password_hash))

    def test_valid_token(self):
        self.assertIs(self._verify(make_setup_token(self.user, secret_key=self.key)), self.user)

    def test_expired_token(self):
        token = make_setup_token(self.user, secret_key=self.key)
        self.assertIsNone(self._verify(token, max_age=-1))

    def test_invalid_after_use(self):
        token = make_setup_token(self.user, secret_key=self.key)
        self.user.password_hash = generate_password_hash("new-password-123")
        self.assertTrue(has_usable_password(self.user))
        self.assertIsNone(self._verify(token))

    def test_tampered_wrong_key_or_inactive(self):
        token = make_setup_token(self.user, secret_key=self.key)
        self.assertIsNone(self._verify(token + "x"))
        self.assertIsNone(self._verify("garbage"))
        self.assertIsNone(self._verify(None))
        self.assertIsNone(verify_setup_token(token, secret_key="other", load_user=self.users.get))
        self.user.is_active = False
        self.assertIsNone(self._verify(token))


if __name__ == "__main__":
    unittest.main()
