from flask import Blueprint, current_app, g, request
from sqlalchemy.orm import selectinload

from app.models import BusinessInvoice, CallLog, Order
from app.services.billing import (
    business_month_stats,
    invoice_internal,
    invoice_payload,
    month_bounds,
    number_rent_usd,
    pricing_for,
    rate_for_month,
    sync_twilio_costs,
)
from app.services.platform_ops import commission_pct, return_report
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

    business = g.current_business
    calls = (
        CallLog.query.filter(
            CallLog.business_id == business.id,
            CallLog.start_time >= start,
            CallLog.start_time < end,
        )
        .order_by(CallLog.start_time)
        .all()
    )
    invoice = BusinessInvoice.query.filter_by(business_id=business.id, month=month).first()
    if not invoice:
        sync_twilio_costs(calls)

    pricing = pricing_for(business)
    stats = business_month_stats(business, calls, month)
    orders = (
        Order.query.options(selectinload(Order.items))
        .filter(Order.business_id == business.id, Order.created_at >= start, Order.created_at < end)
        .all()
    )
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
        "invoice": None,
        "statement": [
            invoice_payload(item)
            for item in BusinessInvoice.query.filter_by(business_id=business.id).order_by(BusinessInvoice.month.desc()).limit(12)
        ],
        "return": return_report(orders, calls, commission_pct(business.settings, current_app.config["APP_COMMISSION_PCT"])),
    }
    payload["balance_mxn"] = round(sum(item["total_mxn"] for item in payload["statement"] if item["status"] == "pending"), 2)
    if invoice:
        # A closed month shows what was frozen, not a recalculation with today's price.
        frozen = invoice_payload(invoice)
        payload.update(
            {
                "calls": invoice.calls,
                "minutes": frozen["minutes"],
                "orders": invoice.orders,
                "base_mxn": frozen["base_mxn"],
                "usage_mxn": frozen["usage_mxn"],
                "total_mxn": frozen["total_mxn"],
                "calls_without_cost": 0,
                "invoice": frozen,
            }
        )
    if is_platform_admin(g.current_user):
        payload["internal"] = {
            "gemini_usd": stats["gemini_usd"],
            "twilio_usd": stats["twilio_usd"],
            "number_usd": float(number_rent_usd(business)),
            "provider_usd": stats["provider_usd"],
            "provider_mxn": stats["provider_mxn"],
            "margin_mxn": stats["margin_mxn"],
            "usd_mxn": float(rate_for_month(month)),
            "markup": float(pricing["markup"]),
        }
        if invoice:
            payload["internal"].update(invoice_internal(invoice))
    return success(payload)
