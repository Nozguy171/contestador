import json
import os
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from flask import current_app
from twilio.rest import Client

from app.extensions import db

# Months are cut at midnight in the platform's local time, not UTC.
BILLING_TZ = ZoneInfo(os.getenv("BILLING_TIMEZONE", "America/Tijuana"))
DUNNING_MESSAGE = "Tu cuenta está suspendida por un pago pendiente."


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


def to_local(moment: datetime) -> datetime:
    # SQLite (tests) hands back naive datetimes; they are stored as UTC.
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(BILLING_TZ)


def current_month(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(BILLING_TZ).strftime("%Y-%m")


def month_bounds(raw: str | None) -> tuple[datetime, datetime, str]:
    try:
        year, month = (int(part) for part in (raw or current_month()).split("-"))
        start = datetime(year, month, 1, tzinfo=BILLING_TZ)
    except ValueError as exc:
        raise ValueError("Mes inválido.") from exc
    end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=BILLING_TZ)
    return start, end, f"{year:04d}-{month:02d}"


def previous_months(month: str, count: int) -> list[str]:
    """`count` months ending at `month` (inclusive), oldest first."""
    year, mon = (int(part) for part in month.split("-"))
    out = []
    for _ in range(count):
        out.append(f"{year:04d}-{mon:02d}")
        year, mon = (year - 1, 12) if mon == 1 else (year, mon - 1)
    return out[::-1]


def summarize_calls(calls, pricing: dict, usd_mxn, number_usd=0) -> dict:
    """`number_usd` is the monthly phone number rent: it is our cost, covered by the base, not marked up."""
    rate = _dec(usd_mxn)
    number = _dec(number_usd)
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
        day = to_local(call.start_time).date().isoformat()
        row = days.setdefault(day, {"date": day, "calls": 0, "seconds": 0, "provider_mxn": Decimal(0)})
        row["calls"] += 1
        row["seconds"] += call.duration_seconds or 0
        row["provider_mxn"] += call_usd * rate

    count = sum(row["calls"] for row in days.values())
    calls_mxn = (gemini + twilio) * rate
    provider_usd = gemini + twilio + number
    provider_mxn = provider_usd * rate
    usage_mxn = calls_mxn * markup
    charge_mxn = base + usage_mxn
    margin_mxn = charge_mxn - provider_mxn
    return {
        "calls": count,
        "minutes": round(seconds / 60, 1),
        "orders": orders,
        "gemini_usd": _money(gemini, "0.0001"),
        "twilio_usd": _money(twilio, "0.0001"),
        "number_usd": _money(number, "0.0001"),
        "provider_usd": _money(provider_usd, "0.0001"),
        "provider_mxn": _money(provider_mxn),
        "usage_mxn": _money(usage_mxn),
        "charge_mxn": _money(charge_mxn),
        "margin_mxn": _money(margin_mxn),
        "margin_pct": _money(margin_mxn / charge_mxn * 100, "0.1") if charge_mxn else 0.0,
        "cost_per_call_mxn": _money(calls_mxn / count) if count else 0.0,
        "avg_minutes": round(seconds / 60 / count, 2) if count else 0.0,
        "cost_per_minute_usd": _money((gemini + twilio) / (Decimal(seconds) / 60), "0.0001") if seconds else 0.0,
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


def sync_twilio_costs(calls, limit: int | None = 25) -> int:
    """Twilio prices a call a few minutes after it ends; fetch the ones still missing."""
    sid = current_app.config.get("TWILIO_ACCOUNT_SID")
    token = current_app.config.get("TWILIO_AUTH_TOKEN")
    if not sid or not token:
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=3)
    pending = [
        call for call in calls
        if call.twilio_cost_usd is None and call.provider_call_sid and call.end_time and call.end_time < cutoff
    ][:limit]
    if not pending:
        return 0
    client = Client(sid, token)
    updated = 0
    for call in pending:
        try:
            price = client.calls(call.provider_call_sid).fetch().price
        except Exception:
            current_app.logger.warning("Could not fetch Twilio price for call %s", call.id)
            continue
        if price is not None:
            call.twilio_cost_usd = abs(Decimal(str(price)))
            updated += 1
    db.session.commit()
    return updated



# --- Exchange rate -----------------------------------------------------------

BANXICO_FIX_URL = "https://www.banxico.org.mx/SieAPIRest/service/v1/series/SF43718/datos/{start}/{end}"


def rate_for_month(month: str) -> Decimal:
    """Stored rate for the month, else the latest earlier one, else BILLING_USD_MXN."""
    from app.models import ExchangeRate

    row = (
        ExchangeRate.query.filter(ExchangeRate.month <= month).order_by(ExchangeRate.month.desc()).first()
    )
    return _dec(row.usd_mxn) if row else _dec(current_app.config["BILLING_USD_MXN"])


def fetch_banxico_fix(month: str, token: str, opener=urllib.request.urlopen) -> Decimal | None:
    """Average FIX of the month from Banxico SIE; None when there is no published value."""
    start, end, _ = month_bounds(month)
    last_day = (end - timedelta(days=1)).date()
    url = BANXICO_FIX_URL.format(start=start.date().isoformat(), end=last_day.isoformat())
    request = urllib.request.Request(url, headers={"Bmx-Token": token, "Accept": "application/json"})
    with opener(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))
    values = []
    for series in payload.get("bmx", {}).get("series", []):
        for item in series.get("datos") or []:
            try:
                values.append(Decimal(str(item.get("dato", "")).replace(",", "")))
            except Exception:
                continue
    if not values:
        return None
    return (sum(values) / len(values)).quantize(Decimal("0.0001"))


def save_exchange_rate(month: str, usd_mxn, source: str):
    from app.models import ExchangeRate

    row = ExchangeRate.query.filter_by(month=month).first() or ExchangeRate(month=month)
    row.usd_mxn = _dec(usd_mxn)
    row.source = source
    db.session.add(row)
    db.session.commit()
    return row


# --- Monthly close -------------------------------------------------------------


def previous_month(month: str) -> str:
    return previous_months(month, 2)[0]


def number_rent_usd(business, config=None) -> Decimal:
    config = config if config is not None else current_app.config
    return _dec(config.get("TWILIO_NUMBER_MONTHLY_USD", 0)) if business.twilio_phone_number else Decimal(0)


def business_month_stats(business, calls, month: str) -> dict:
    return summarize_calls(calls, pricing_for(business), rate_for_month(month), number_rent_usd(business))


def close_month(month: str | None = None, today: date | None = None) -> list:
    """Freeze `month` (default: the previous one) for every business that owes something. Idempotent."""
    from app.models import Business, BusinessInvoice, CallLog

    today = today or datetime.now(timezone.utc).astimezone(BILLING_TZ).date()
    month = month or previous_month(current_month())
    if month >= current_month():
        raise ValueError("Solo se cierran meses terminados.")
    start, end, month = month_bounds(month)
    rate = rate_for_month(month)
    created = []
    for business in Business.query.order_by(Business.id).all():
        if BusinessInvoice.query.filter_by(business_id=business.id, month=month).first():
            continue
        if business.created_at and business.created_at.replace(tzinfo=business.created_at.tzinfo or timezone.utc) >= end:
            continue
        calls = (
            CallLog.query.filter(CallLog.business_id == business.id, CallLog.start_time >= start, CallLog.start_time < end)
            .order_by(CallLog.start_time)
            .all()
        )
        blocked_all_month = business.is_blocked and business.blocked_at and business.blocked_at.replace(
            tzinfo=business.blocked_at.tzinfo or timezone.utc
        ) < start
        if blocked_all_month and not calls:
            continue
        sync_twilio_costs(calls, limit=None)
        pricing = pricing_for(business)
        stats = summarize_calls(calls, pricing, rate, number_rent_usd(business))
        invoice = BusinessInvoice(
            business_id=business.id,
            month=month,
            calls=stats["calls"],
            minutes=Decimal(str(stats["minutes"])),
            orders=stats["orders"],
            base_mxn=pricing["base_mxn"],
            usage_mxn=Decimal(str(stats["usage_mxn"])),
            total_mxn=Decimal(str(stats["charge_mxn"])),
            provider_mxn=Decimal(str(stats["provider_mxn"])),
            usd_mxn=rate,
            markup=pricing["markup"],
            due_on=end.date(),
        )
        db.session.add(invoice)
        created.append(invoice)
    db.session.commit()
    return created


def days_overdue(invoice, today: date | None = None) -> int:
    today = today or datetime.now(timezone.utc).astimezone(BILLING_TZ).date()
    return max((today - invoice.due_on).days, 0)


def invoice_payload(invoice, today: date | None = None) -> dict:
    return {
        "id": invoice.id,
        "business_id": invoice.business_id,
        "month": invoice.month,
        "calls": invoice.calls,
        "minutes": float(invoice.minutes or 0),
        "orders": invoice.orders,
        "base_mxn": float(invoice.base_mxn),
        "usage_mxn": float(invoice.usage_mxn),
        "total_mxn": float(invoice.total_mxn),
        "status": invoice.status,
        "due_on": invoice.due_on.isoformat(),
        "days_overdue": days_overdue(invoice, today) if invoice.status == "pending" else 0,
        "paid_at": invoice.paid_at.isoformat() if invoice.paid_at else None,
        "payment_method": invoice.payment_method,
        "payment_reference": invoice.payment_reference,
    }


def invoice_internal(invoice) -> dict:
    return {
        "provider_mxn": float(invoice.provider_mxn),
        "margin_mxn": float(invoice.total_mxn - invoice.provider_mxn),
        "usd_mxn": float(invoice.usd_mxn),
        "markup": float(invoice.markup),
    }


def mark_invoice_paid(invoice, method: str | None, reference: str | None) -> None:
    from app.models import BusinessInvoice

    invoice.status = "paid"
    invoice.paid_at = datetime.now(timezone.utc)
    invoice.payment_method = method
    invoice.payment_reference = reference
    business = invoice.business
    still_overdue = BusinessInvoice.query.filter(
        BusinessInvoice.business_id == business.id,
        BusinessInvoice.status == "pending",
        BusinessInvoice.id != invoice.id,
    ).count()
    # shortcut: the dunning block is recognised by its message; a dedicated column would survive edits to it.
    if business.is_blocked and business.blocked_message == DUNNING_MESSAGE and not still_overdue:
        business.is_blocked = False
        business.blocked_message = None
        business.blocked_at = None
    db.session.commit()


def run_dunning(grace_days: int, today: date | None = None) -> list:
    """Block every unblocked business with a pending invoice more than `grace_days` past due. No messages are sent."""
    from app.models import Business, BusinessInvoice

    today = today or datetime.now(timezone.utc).astimezone(BILLING_TZ).date()
    cutoff = today - timedelta(days=grace_days)
    rows = (
        db.session.query(Business)
        .join(BusinessInvoice, BusinessInvoice.business_id == Business.id)
        .filter(BusinessInvoice.status == "pending", BusinessInvoice.due_on < cutoff, Business.is_blocked.is_(False))
        .distinct()
        .all()
    )
    for business in rows:
        business.is_blocked = True
        business.blocked_message = DUNNING_MESSAGE
        business.blocked_at = datetime.now(timezone.utc)
    db.session.commit()
    return rows
