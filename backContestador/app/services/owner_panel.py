"""Pure helpers for the owner panel: kitchen window, daily cash report, driver links, half-finished calls."""

import hashlib
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

KITCHEN_ACTIVE_STATUSES = ("new", "confirmed", "preparing", "ready", "out_for_delivery")
DRIVER_LINK_SALT = "driver-link"
DRIVER_LINK_MAX_AGE_SECONDS = 24 * 3600
APP_CHANNELS = ("didi", "rappi", "uber")


def _zone(timezone_name):
    try:
        return ZoneInfo(timezone_name or "America/Tijuana")
    except ZoneInfoNotFoundError:
        return ZoneInfo("America/Tijuana")


def local_day_bounds(timezone_name, day=None, now=None):
    """UTC [start, end) of the business's local day; today when `day` is None."""
    zone = _zone(timezone_name)
    if day is None:
        day = (now or datetime.now(timezone.utc)).astimezone(zone).date()
    if isinstance(day, str):
        day = date.fromisoformat(day)
    start = datetime.combine(day, time.min, tzinfo=zone)
    end = start + timedelta(days=1)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc), day


def _value(raw):
    return getattr(raw, "value", raw)


def _dec(raw):
    return Decimal(str(raw or 0))


def _money(raw):
    return float(_dec(raw).quantize(Decimal("0.01")))


def channel_of(source):
    source = str(_value(source) or "voice")
    if source == "kiosk":
        return "pos"
    return source


def change_due(order):
    if str(_value(order.payment_method)) != "cash" or order.cash_change_for is None:
        return Decimal("0")
    return max(Decimal("0"), _dec(order.cash_change_for) - _dec(order.total))


def cash_report(orders, commissions=None):
    """Day close: totals by payment method, channel and driver. Cancelled orders are listed apart."""
    commissions = commissions or {}
    by_payment, by_channel, by_driver = {}, {}, {}
    total, count, cancelled = Decimal("0"), 0, 0
    for order in orders:
        if str(_value(order.status)) == "cancelled":
            cancelled += 1
            continue
        amount = _dec(order.total)
        payment = str(_value(order.payment_method))
        channel = channel_of(order.source)
        total += amount
        count += 1
        for bucket, key in ((by_payment, payment), (by_channel, channel)):
            row = bucket.setdefault(key, {"count": 0, "total": Decimal("0")})
            row["count"] += 1
            row["total"] += amount
        if order.driver_name:
            key = (order.driver_name.strip(), (order.driver_phone or "").strip())
            row = by_driver.setdefault(key, {"count": 0, "total": Decimal("0"), "cash": Decimal("0"), "change": Decimal("0"), "pending": 0})
            row["count"] += 1
            row["total"] += amount
            if payment == "cash":
                row["cash"] += amount
                row["change"] += change_due(order)
            if str(_value(order.status)) != "delivered":
                row["pending"] += 1

    def rows(bucket):
        return [{"key": key, "count": row["count"], "total": _money(row["total"])} for key, row in sorted(bucket.items())]

    channel_rows = rows(by_channel)
    for row in channel_rows:
        rate = commissions.get(row["key"])
        if rate is not None:
            row["commission_pct"] = float(rate)
            row["commission"] = _money(_dec(row["total"]) * _dec(rate) / 100)
            row["net"] = _money(_dec(row["total"]) - _dec(row["commission"]))
    return {
        "orders": count,
        "cancelled": cancelled,
        "total": _money(total),
        "by_payment": rows(by_payment),
        "by_channel": channel_rows,
        "by_driver": [
            {
                "name": name,
                "phone": phone or None,
                "count": row["count"],
                "total": _money(row["total"]),
                "cash_expected": _money(row["cash"]),
                "change_to_carry": _money(row["change"]),
                "pending": row["pending"],
            }
            for (name, phone), row in sorted(by_driver.items())
        ],
    }


def _driver_fingerprint(order):
    # Reassigning the driver changes the fingerprint, so the previous driver's link stops working.
    raw = f"{order.id}:{order.driver_name or ''}:{order.driver_phone or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()[:12]


def make_driver_token(order, secret_key):
    return URLSafeTimedSerializer(secret_key, salt=DRIVER_LINK_SALT).dumps({"o": order.id, "fp": _driver_fingerprint(order)})


def verify_driver_token(token, secret_key, load_order, max_age=DRIVER_LINK_MAX_AGE_SECONDS):
    """Return the order the link belongs to, or None if the link is invalid, expired or reassigned."""
    if not token or not isinstance(token, str):
        return None
    try:
        data = URLSafeTimedSerializer(secret_key, salt=DRIVER_LINK_SALT).loads(token, max_age=max_age)
    except (SignatureExpired, BadSignature):
        return None
    if not isinstance(data, dict):
        return None
    order = load_order(data.get("o"))
    if not order or not order.driver_name or data.get("fp") != _driver_fingerprint(order):
        return None
    return order


def draft_cart_items(draft_cart):
    draft = draft_cart if isinstance(draft_cart, dict) else {}
    items = draft.get("items")
    return items if isinstance(items, list) else []


def draft_cart_total(draft_cart):
    draft = draft_cart if isinstance(draft_cart, dict) else {}
    quote = draft.get("quote") if isinstance(draft.get("quote"), dict) else {}
    if quote.get("total") is not None:
        return _money(quote["total"])
    return _money(sum((_dec(item.get("line_total")) for item in draft_cart_items(draft) if isinstance(item, dict)), Decimal("0")))
