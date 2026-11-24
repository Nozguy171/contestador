from datetime import datetime, timedelta, timezone
from decimal import Decimal

from flask import current_app
from twilio.rest import Client

from app.extensions import db


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal, places: str = "0.01") -> float:
    return float(value.quantize(Decimal(places)))


def pricing_for(business, config=None) -> dict:
    """Per-business override when set, else the global BILLING_* defaults."""
    config = config if config is not None else current_app.config
    base = business.pricing_base_mxn
    markup = business.pricing_markup
    return {
        "base_mxn": _dec(base if base is not None else config["BILLING_BASE_MXN"]),
        "markup": _dec(markup if markup is not None else config["BILLING_MARKUP"]),
        "uses_default": base is None and markup is None,
    }


def pricing_payload(pricing: dict) -> dict:
    return {"base_mxn": float(pricing["base_mxn"]), "markup": float(pricing["markup"]), "uses_default": pricing["uses_default"]}


def month_bounds(raw: str | None) -> tuple[datetime, datetime, str]:
    now = datetime.now(timezone.utc)
    try:
        year, month = (int(part) for part in (raw or now.strftime("%Y-%m")).split("-"))
        start = datetime(year, month, 1, tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError("Mes inválido.") from exc
    end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=timezone.utc)
    return start, end, f"{year:04d}-{month:02d}"


def previous_months(month: str, count: int) -> list[str]:
    """`count` months ending at `month` (inclusive), oldest first."""
    year, mon = (int(part) for part in month.split("-"))
    out = []
    for _ in range(count):
        out.append(f"{year:04d}-{mon:02d}")
        year, mon = (year - 1, 12) if mon == 1 else (year, mon - 1)
    return out[::-1]


def summarize_calls(calls, pricing: dict, usd_mxn) -> dict:
    rate = _dec(usd_mxn)
    base, markup = pricing["base_mxn"], pricing["markup"]
    gemini = twilio = Decimal(0)
    seconds = orders = pending = 0
    days: dict[str, dict] = {}
    for call in calls:
        call_usd = _dec(call.gemini_cost_usd) + _dec(call.twilio_cost_usd)
        gemini += _dec(call.gemini_cost_usd)
        twilio += _dec(call.twilio_cost_usd)
        seconds += call.duration_seconds or 0
        orders += 1 if call.resulted_in_order else 0
        if call.gemini_cost_usd is None or call.twilio_cost_usd is None:
            pending += 1
        day = call.start_time.date().isoformat()
        row = days.setdefault(day, {"date": day, "calls": 0, "seconds": 0, "provider_mxn": Decimal(0)})
        row["calls"] += 1
        row["seconds"] += call.duration_seconds or 0
        row["provider_mxn"] += call_usd * rate

    count = sum(row["calls"] for row in days.values())
    provider_usd = gemini + twilio
    provider_mxn = provider_usd * rate
    usage_mxn = provider_mxn * markup
    charge_mxn = base + usage_mxn
    margin_mxn = charge_mxn - provider_mxn
    return {
        "calls": count,
        "minutes": round(seconds / 60, 1),
        "orders": orders,
        "gemini_usd": _money(gemini, "0.0001"),
        "twilio_usd": _money(twilio, "0.0001"),
        "provider_usd": _money(provider_usd, "0.0001"),
        "provider_mxn": _money(provider_mxn),
        "usage_mxn": _money(usage_mxn),
        "charge_mxn": _money(charge_mxn),
        "margin_mxn": _money(margin_mxn),
        "margin_pct": _money(margin_mxn / charge_mxn * 100, "0.1") if charge_mxn else 0.0,
        "cost_per_call_mxn": _money(provider_mxn / count) if count else 0.0,
        "avg_minutes": round(seconds / 60 / count, 2) if count else 0.0,
        "cost_per_minute_usd": _money(provider_usd / (Decimal(seconds) / 60), "0.0001") if seconds else 0.0,
        "calls_without_cost": pending,
        "daily": [
            {
                "date": row["date"],
                "calls": row["calls"],
                "minutes": round(row["seconds"] / 60, 1),
                "provider_mxn": _money(row["provider_mxn"]),
                # Daily charge is usage only; the monthly base is not spread over days.
                "charge_mxn": _money(row["provider_mxn"] * markup),
            }
            for row in sorted(days.values(), key=lambda item: item["date"])
        ],
    }


def sync_twilio_costs(calls, limit: int = 25) -> None:
    """Twilio prices a call a few minutes after it ends; fetch the ones still missing."""
    sid = current_app.config.get("TWILIO_ACCOUNT_SID")
    token = current_app.config.get("TWILIO_AUTH_TOKEN")
    if not sid or not token:
        return
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=3)
    pending = [
        call for call in calls
        if call.twilio_cost_usd is None and call.provider_call_sid and call.end_time and call.end_time < cutoff
    ][:limit]
    if not pending:
        return
    client = Client(sid, token)
    for call in pending:
        try:
            price = client.calls(call.provider_call_sid).fetch().price
        except Exception:
            current_app.logger.warning("Could not fetch Twilio price for call %s", call.id)
            continue
        if price is not None:
            call.twilio_cost_usd = abs(Decimal(str(price)))
    db.session.commit()
