from flask import Blueprint, current_app, g, request

from app.models import CallLog
from app.services.billing import month_bounds, pricing_for, summarize_calls, sync_twilio_costs
from app.utils.auth import is_platform_admin, require_business
from app.utils.responses import error, success

bp = Blueprint("usage", __name__, url_prefix="/api/v1/usage")


@bp.get("")
@require_business("manager")
def get_usage():
    try:
        start, end, month = month_bounds(request.args.get("month"))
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

    rate = current_app.config["BILLING_USD_MXN"]
    pricing = pricing_for(g.current_business)
    stats = summarize_calls(calls, pricing, rate)
    payload = {
        "month": month,
        "calls": stats["calls"],
        "minutes": stats["minutes"],
        "orders": stats["orders"],
        "calls_without_cost": stats["calls_without_cost"],
        "base_mxn": float(pricing["base_mxn"]),
        "usage_mxn": stats["usage_mxn"],
        "total_mxn": stats["charge_mxn"],
        "daily": [
            {"date": row["date"], "calls": row["calls"], "minutes": row["minutes"], "charge_mxn": row["charge_mxn"]}
            for row in stats["daily"]
        ],
    }
    if is_platform_admin(g.current_user):
        payload["internal"] = {
            "gemini_usd": stats["gemini_usd"],
            "twilio_usd": stats["twilio_usd"],
            "provider_usd": stats["provider_usd"],
            "provider_mxn": stats["provider_mxn"],
            "margin_mxn": stats["margin_mxn"],
            "usd_mxn": float(rate),
            "markup": float(pricing["markup"]),
        }
    return success(payload)
