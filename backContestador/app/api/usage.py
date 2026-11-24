from datetime import datetime, timedelta, timezone
from decimal import Decimal

from flask import Blueprint, current_app, g, request
from twilio.rest import Client

from app.extensions import db
from app.models import CallLog
from app.utils.auth import require_business
from app.utils.responses import error, success

bp = Blueprint("usage", __name__, url_prefix="/api/v1/usage")


def _month_bounds(raw: str | None) -> tuple[datetime, datetime, str]:
    now = datetime.now(timezone.utc)
    try:
        year, month = (int(part) for part in (raw or now.strftime("%Y-%m")).split("-"))
        start = datetime(year, month, 1, tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError("Mes inválido.") from exc
    end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=timezone.utc)
    return start, end, f"{year:04d}-{month:02d}"


def sync_twilio_costs(calls: list[CallLog], limit: int = 25) -> None:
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


@bp.get("")
@require_business("manager")
def get_usage():
    try:
        start, end, month = _month_bounds(request.args.get("month"))
    except ValueError as exc:
        return error(str(exc), 400)

    calls = (
        CallLog.query.filter(
            CallLog.business_id == g.current_business.id,
            CallLog.start_time >= start,
            CallLog.start_time < end,
        )
        .order_by(CallLog.start_time)
        .all()
    )
    sync_twilio_costs(calls)

    config = current_app.config
    rate = Decimal(str(config["BILLING_USD_MXN"]))
    markup = Decimal(str(config["BILLING_MARKUP"]))
    base = Decimal(str(config["BILLING_BASE_MXN"]))

    days: dict[str, dict] = {}
    totals = {"calls": 0, "seconds": 0, "orders": 0, "gemini_usd": Decimal(0), "twilio_usd": Decimal(0), "pending_cost": 0}
    for call in calls:
        day = call.start_time.date().isoformat()
        row = days.setdefault(day, {"date": day, "calls": 0, "minutes": 0.0, "charge_mxn": Decimal(0)})
        cost = Decimal(call.gemini_cost_usd or 0) + Decimal(call.twilio_cost_usd or 0)
        totals["calls"] += 1
        totals["seconds"] += call.duration_seconds or 0
        totals["orders"] += 1 if call.resulted_in_order else 0
        totals["gemini_usd"] += Decimal(call.gemini_cost_usd or 0)
        totals["twilio_usd"] += Decimal(call.twilio_cost_usd or 0)
        if call.twilio_cost_usd is None or call.gemini_cost_usd is None:
            totals["pending_cost"] += 1
        row["calls"] += 1
        row["minutes"] += (call.duration_seconds or 0) / 60
        row["charge_mxn"] += cost * rate * markup

    provider_usd = totals["gemini_usd"] + totals["twilio_usd"]
    usage_mxn = provider_usd * rate * markup
    payload = {
        "month": month,
        "calls": totals["calls"],
        "minutes": round(totals["seconds"] / 60, 1),
        "orders": totals["orders"],
        "calls_without_cost": totals["pending_cost"],
        "base_mxn": float(base),
        "usage_mxn": float(round(usage_mxn, 2)),
        "total_mxn": float(round(base + usage_mxn, 2)),
        "daily": [
            {**row, "minutes": round(row["minutes"], 1), "charge_mxn": float(round(row["charge_mxn"], 2))}
            for row in days.values()
        ],
    }
    if (g.current_user.email or "").lower() in config["PLATFORM_ADMIN_EMAILS"]:
        provider_mxn = provider_usd * rate
        payload["internal"] = {
            "gemini_usd": float(round(totals["gemini_usd"], 4)),
            "twilio_usd": float(round(totals["twilio_usd"], 4)),
            "provider_usd": float(round(provider_usd, 4)),
            "provider_mxn": float(round(provider_mxn, 2)),
            "margin_mxn": float(round(base + usage_mxn - provider_mxn, 2)),
            "usd_mxn": float(rate),
            "markup": float(markup),
        }
    return success(payload)
