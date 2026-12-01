from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, g, request
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.api.businesses import _e164_or_none, _twilio_number_is_available
from app.models import (
    AdminAccessLog,
    BotConfig,
    Business,
    BusinessInvoice,
    BusinessUser,
    CallLog,
    CallLogToolCall,
    Order,
    Product,
    User,
)
from app.services.accounts import create_business_with_owner, has_usable_password, set_unusable_password, setup_url
from app.models.enums import BusinessRole, OrderStatus
from app.services.billing import (
    business_month_stats,
    current_month,
    invoice_internal,
    invoice_payload,
    mark_invoice_paid,
    month_bounds,
    previous_month,
    previous_months,
    pricing_for,
    pricing_payload,
    rate_for_month,
    sync_twilio_costs,
    to_local,
)
from app.services import platform_ops
from app.utils.auth import platform_contact, record_admin_access, require_platform_admin
from app.utils.responses import error, success
from app.utils.serialization import serialize_value

bp = Blueprint("admin", __name__, url_prefix="/api/v1/admin")


def _calls_in(start, end, business_id=None):
    query = CallLog.query.options(selectinload(CallLog.error_flags)).filter(CallLog.start_time >= start, CallLog.start_time < end)
    if business_id is not None:
        query = query.filter(CallLog.business_id == business_id)
    return query.order_by(CallLog.start_time).all()


def _call_counts(start, end) -> dict[int, int]:
    rows = (
        db.session.query(CallLog.business_id, func.count(CallLog.id))
        .filter(CallLog.start_time >= start, CallLog.start_time < end)
        .group_by(CallLog.business_id)
        .all()
    )
    return {row[0]: row[1] for row in rows}


def _owed(business_id=None) -> dict[int, float]:
    query = db.session.query(BusinessInvoice.business_id, func.coalesce(func.sum(BusinessInvoice.total_mxn), 0)).filter(
        BusinessInvoice.status == "pending"
    )
    if business_id is not None:
        query = query.filter(BusinessInvoice.business_id == business_id)
    return {row[0]: float(row[1]) for row in query.group_by(BusinessInvoice.business_id).all()}


def _order_revenue(start, end, business_id=None) -> dict[int, float]:
    query = db.session.query(Order.business_id, func.coalesce(func.sum(Order.total), 0)).filter(
        Order.created_at >= start,
        Order.created_at < end,
        Order.status != OrderStatus.CANCELLED,
    )
    if business_id is not None:
        query = query.filter(Order.business_id == business_id)
    return {row[0]: float(row[1]) for row in query.group_by(Order.business_id).all()}


def _business_row(business, calls, revenue: dict[int, float], month: str, previous_calls: int, owed: dict[int, float]) -> tuple[dict, list]:
    pricing = pricing_for(business)
    stats = business_month_stats(business, calls, month)
    daily = stats.pop("daily")
    row = {
        "id": business.id,
        "name": business.name,
        "created_at": serialize_value(business.created_at),
        "twilio_phone_number": business.twilio_phone_number,
        "is_blocked": business.is_blocked,
        "blocked_message": business.blocked_message,
        "owners": [m.user.email for m in business.users if m.role == BusinessRole.OWNER],
        "pricing": pricing_payload(pricing),
        "stats": stats,
        "order_revenue_mxn": round(revenue.get(business.id, 0.0), 2),
        "owed_mxn": round(owed.get(business.id, 0.0), 2),
        "health": platform_ops.health(calls, previous_calls, bool(business.settings is None or business.settings.voice_enabled)),
        "last_call_at": serialize_value(
            db.session.query(func.max(CallLog.start_time)).filter(CallLog.business_id == business.id).scalar()
        ),
    }
    return row, daily


def _member_payload(membership) -> dict:
    user = membership.user
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": membership.role.value,
        "is_active": user.is_active,
        "created_at": serialize_value(user.created_at),
    }


def _new_user(name, email):
    user = User(name=name, first_name=name, email=email, is_active=True)
    set_unusable_password(user)
    db.session.add(user)
    db.session.flush()
    return user


def _get_business(business_id):
    return db.session.get(Business, business_id)


@bp.get("/settings")
@require_platform_admin
def get_settings():
    config = current_app.config
    return success(
        {
            "base_mxn": float(config["BILLING_BASE_MXN"]),
            "markup": float(config["BILLING_MARKUP"]),
            "usd_mxn": float(rate_for_month(current_month())),
            "est_cost_per_min_usd": float(config["VOICE_EST_COST_PER_MIN_USD"]),
            "number_monthly_usd": float(config["TWILIO_NUMBER_MONTHLY_USD"]),
            "dunning_days": config["BILLING_DUNNING_DAYS"],
            "demo_number": config.get("DEMO_TWILIO_NUMBER") or None,
            "contact": platform_contact(),
        }
    )


@bp.get("/businesses")
@require_platform_admin
def list_businesses():
    try:
        start, end, month = month_bounds(request.args.get("month"))
    except ValueError as exc:
        return error(str(exc), 400)

    calls = _calls_in(start, end)
    sync_twilio_costs(calls)
    by_business = defaultdict(list)
    for call in calls:
        by_business[call.business_id].append(call)
    revenue = _order_revenue(start, end)
    previous_start, previous_end, _ = month_bounds(previous_month(month))
    previous = _call_counts(previous_start, previous_end)
    owed = _owed()

    rows = [
        _business_row(b, by_business[b.id], revenue, month, previous.get(b.id, 0), owed)[0]
        for b in Business.query.order_by(Business.name).all()
    ]
    # Riskiest first; blocked accounts go last, they are already handled.
    rows.sort(key=lambda row: (row["is_blocked"], -row["health"]["score"], row["name"].casefold()))
    totals = {
        "businesses": len(rows), "active": 0, "blocked": 0, "calls": 0, "minutes": 0.0, "orders": 0,
        "order_revenue_mxn": 0.0, "base_mxn": 0.0, "usage_mxn": 0.0,
        "provider_mxn": 0.0, "charge_mxn": 0.0, "margin_mxn": 0.0, "owed_mxn": 0.0,
    }
    for row in rows:
        for key in ("calls", "minutes", "orders", "usage_mxn", "provider_mxn", "charge_mxn", "margin_mxn"):
            totals[key] += row["stats"][key]
        totals["order_revenue_mxn"] += row["order_revenue_mxn"]
        totals["owed_mxn"] += row["owed_mxn"]
        totals["blocked" if row["is_blocked"] else "active"] += 1
        if not row["is_blocked"]:
            totals["base_mxn"] += row["pricing"]["base_mxn"]
    totals = {key: round(value, 2) if isinstance(value, float) else value for key, value in totals.items()}
    return success({"month": month, "totals": totals, "businesses": rows})


def _readiness(business) -> list[dict]:
    owners = [m.user for m in business.users if m.role == BusinessRole.OWNER]
    return platform_ops.readiness(
        business,
        active_products=Product.query.filter_by(business_id=business.id, is_active=True).count(),
        has_password=any(has_usable_password(user) for user in owners),
        has_call=db.session.query(CallLog.id).filter(CallLog.business_id == business.id).first() is not None,
    )


@bp.get("/businesses/<int:business_id>")
@require_platform_admin
def get_business(business_id):
    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    try:
        start, end, month = month_bounds(request.args.get("month"))
    except ValueError as exc:
        return error(str(exc), 400)

    calls = _calls_in(start, end, business.id)
    sync_twilio_costs(calls)
    previous_start, previous_end, _ = month_bounds(previous_month(month))
    row, daily = _business_row(
        business,
        calls,
        _order_revenue(start, end, business.id),
        month,
        _call_counts(previous_start, previous_end).get(business.id, 0),
        _owed(business.id),
    )

    invoices = {
        invoice.month: invoice
        for invoice in BusinessInvoice.query.filter_by(business_id=business.id).order_by(BusinessInvoice.month.desc()).all()
    }
    history = []
    for past in previous_months(month, 6):
        invoice = invoices.get(past)
        if invoice:
            internal = invoice_internal(invoice)
            history.append(
                {
                    "month": past,
                    "calls": invoice.calls,
                    "provider_mxn": internal["provider_mxn"],
                    "charge_mxn": float(invoice.total_mxn),
                    "margin_mxn": internal["margin_mxn"],
                    "closed": True,
                }
            )
            continue
        past_start, past_end, _ = month_bounds(past)
        past_calls = calls if past == month else _calls_in(past_start, past_end, business.id)
        stats = business_month_stats(business, past_calls, past)
        history.append(
            {
                "month": past,
                "calls": stats["calls"],
                "provider_mxn": stats["provider_mxn"],
                "charge_mxn": stats["charge_mxn"],
                "margin_mxn": stats["margin_mxn"],
                "closed": False,
            }
        )

    users = [_member_payload(m) for m in sorted(business.users, key=lambda item: item.id)]
    access = (
        AdminAccessLog.query.filter_by(business_id=business.id).order_by(AdminAccessLog.created_at.desc()).limit(10).all()
    )
    since = datetime.now(timezone.utc) - timedelta(days=30)
    tool_calls = (
        CallLogToolCall.query.join(CallLog, CallLog.id == CallLogToolCall.call_log_id)
        .filter(CallLog.business_id == business.id, CallLog.start_time >= since)
        .all()
    )
    return success(
        {
            **row,
            "month": month,
            "daily": daily,
            "users": users,
            "history": history,
            "invoices": [invoice_payload(invoice) for invoice in invoices.values()],
            "readiness": _readiness(business),
            "admin_access": [{"email": item.email, "at": serialize_value(item.created_at)} for item in access],
            "menu_gaps": platform_ops.menu_gaps(tool_calls),
        }
    )


def _bounded_decimal(value, low, high, field):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field} inválido.")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{field} inválido.") from exc
    if not number.is_finite() or number < low or number > high:
        raise ValueError(f"{field} debe estar entre {low} y {high}.")
    return number


@bp.patch("/businesses/<int:business_id>/pricing")
@require_platform_admin
def update_pricing(business_id):
    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    data = request.get_json(silent=True) or {}
    try:
        if "base_mxn" in data:
            business.pricing_base_mxn = _bounded_decimal(data["base_mxn"], 0, 100000, "base_mxn")
        if "markup" in data:
            business.pricing_markup = _bounded_decimal(data["markup"], 1, 10, "markup")
    except ValueError as exc:
        return error(str(exc), 400)
    db.session.commit()
    return success(pricing_payload(pricing_for(business)), "Pricing updated")


@bp.post("/businesses/<int:business_id>/block")
@require_platform_admin
def block_business(business_id):
    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get("blocked"), bool):
        return error("blocked must be a boolean", 400)
    message = data.get("message")
    if message is not None and not isinstance(message, str):
        return error("message must be a string", 400)
    message = (message or "").strip()
    if len(message) > 300:
        return error("message must be at most 300 characters", 400)

    business.is_blocked = data["blocked"]
    business.blocked_message = (message or None) if business.is_blocked else None
    business.blocked_at = datetime.now(timezone.utc) if business.is_blocked else None
    db.session.commit()
    current_app.logger.info(
        "Business %s %s by %s", business.id, "blocked" if business.is_blocked else "unblocked", g.current_user.email
    )
    return success(
        {
            "id": business.id,
            "is_blocked": business.is_blocked,
            "blocked_message": business.blocked_message,
            "blocked_at": serialize_value(business.blocked_at),
        }
    )


@bp.post("/users/<int:user_id>/password")
@require_platform_admin
def set_user_password(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return error("User not found", 404)
    password = (request.get_json(silent=True) or {}).get("password")
    if not isinstance(password, str) or len(password) < 8:
        return error("Password must contain at least 8 characters", 400)
    user.set_password(password)
    db.session.commit()
    current_app.logger.info("Password reset for user %s by %s", user.id, g.current_user.email)
    return success({"id": user.id}, "Password updated")


@bp.post("/users/<int:user_id>/active")
@require_platform_admin
def set_user_active(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return error("User not found", 404)
    active = (request.get_json(silent=True) or {}).get("active")
    if not isinstance(active, bool):
        return error("active must be a boolean", 400)
    if not active and user.id == g.current_user.id:
        return error("You cannot deactivate yourself", 400)
    user.is_active = active
    db.session.commit()
    return success({"id": user.id, "is_active": user.is_active})


INVITABLE_ROLES = {"owner", "manager", "agent", "viewer"}


@bp.post("/businesses")
@require_platform_admin
def create_business():
    data = request.get_json(silent=True) or {}
    business_name = str(data.get("business_name") or "").strip()
    owner_name = str(data.get("owner_name") or "").strip()
    owner_email = str(data.get("owner_email") or "").strip().lower()
    if not business_name or not owner_name or "@" not in owner_email:
        return error("business_name, owner_name and owner_email are required", 400)
    if len(business_name) > 160 or len(owner_name) > 120 or len(owner_email) > 255:
        return error("Value too long", 400)
    try:
        twilio_number = _e164_or_none(data.get("twilio_phone_number"), "twilio_phone_number")
        base = _bounded_decimal(data.get("base_mxn"), 0, 100000, "base_mxn")
        markup = _bounded_decimal(data.get("markup"), 1, 10, "markup")
    except ValueError as exc:
        return error(str(exc), 400)
    if User.query.filter_by(email=owner_email).first():
        return error("Email already in use", 409)
    if not _twilio_number_is_available(twilio_number):
        return error("twilio_phone_number is already assigned to another business", 409)

    user = _new_user(owner_name, owner_email)
    business, _ = create_business_with_owner(user, business_name, owner_email)
    business.twilio_phone_number = twilio_number
    business.pricing_base_mxn = base
    business.pricing_markup = markup
    if data.get("template"):
        from app.services.business_templates import apply_template

        try:
            db.session.flush()
            apply_template(business, str(data["template"]))
        except ValueError as exc:
            db.session.rollback()
            return error(str(exc), 400)
    db.session.commit()
    current_app.logger.info("Business %s created by %s", business.id, g.current_user.email)
    return success(
        {
            "business": {"id": business.id, "name": business.name},
            "user": {"id": user.id, "email": user.email},
            "setup_url": setup_url(user),
        },
        "Business created",
        201,
    )


@bp.post("/businesses/<int:business_id>/users")
@require_platform_admin
def add_business_user(business_id):
    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    role = data.get("role")
    if "@" not in email or role not in INVITABLE_ROLES:
        return error("email and role (owner, manager, agent, viewer) are required", 400)
    if len(name) > 120 or len(email) > 255:
        return error("Value too long", 400)

    user = User.query.filter_by(email=email).first()
    if user and BusinessUser.query.filter_by(business_id=business.id, user_id=user.id).first():
        return error("User already belongs to this business", 409)
    if not user:
        if not name:
            return error("name is required for a new user", 400)
        user = _new_user(name, email)
    membership = BusinessUser(business_id=business.id, user_id=user.id, role=BusinessRole(role))
    db.session.add(membership)
    db.session.commit()
    return success({"user": _member_payload(membership), "setup_url": setup_url(user)}, "User added", 201)


@bp.post("/users/<int:user_id>/setup-link")
@require_platform_admin
def user_setup_link(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return error("User not found", 404)
    return success({"setup_url": setup_url(user)})


# --- Billing: invoices and receivables -------------------------------------------


@bp.post("/invoices/<int:invoice_id>/pay")
@require_platform_admin
def pay_invoice(invoice_id):
    invoice = db.session.get(BusinessInvoice, invoice_id)
    if not invoice:
        return error("Factura no encontrada.", 404)
    if invoice.status == "paid":
        return error("La factura ya está pagada.", 409)
    data = request.get_json(silent=True) or {}
    method = str(data.get("method") or "").strip()[:32] or None
    reference = str(data.get("reference") or "").strip()[:120] or None
    mark_invoice_paid(invoice, method, reference)
    current_app.logger.info("Invoice %s marked paid by %s", invoice.id, g.current_user.email)
    return success(invoice_payload(invoice))


@bp.get("/receivables")
@require_platform_admin
def list_receivables():
    rows = (
        BusinessInvoice.query.filter_by(status="pending")
        .order_by(BusinessInvoice.due_on, BusinessInvoice.business_id)
        .all()
    )
    items = [{**invoice_payload(invoice), "business_name": invoice.business.name, "is_blocked": invoice.business.is_blocked} for invoice in rows]
    items.sort(key=lambda item: -item["days_overdue"])
    return success({"items": items, "dunning_days": current_app.config["BILLING_DUNNING_DAYS"]})


# --- Calls: problem inbox, detail and alerts ---------------------------------------


def _days_arg(default=7, maximum=60):
    try:
        return max(1, min(int(request.args.get("days", default)), maximum))
    except ValueError:
        return default


def _call_row(call, business_names) -> dict:
    return {
        "id": call.id,
        "business_id": call.business_id,
        "business_name": business_names.get(call.business_id, ""),
        "phone_number": call.phone_number,
        "start_time": serialize_value(call.start_time),
        "duration_seconds": call.duration_seconds,
        "status": getattr(call.status, "value", call.status),
        "resulted_in_order": call.resulted_in_order,
        "transfer_requested": call.transfer_requested,
        "ai_summary": call.ai_summary,
        "flags": [item.flag for item in call.error_flags],
        "reasons": platform_ops.problem_reasons(call),
    }


@bp.get("/calls/problems")
@require_platform_admin
def list_problem_calls():
    since = datetime.now(timezone.utc) - timedelta(days=_days_arg())
    query = CallLog.query.options(selectinload(CallLog.error_flags)).filter(CallLog.start_time >= since)
    if request.args.get("business_id", "").isdigit():
        query = query.filter(CallLog.business_id == int(request.args["business_id"]))
    names = dict(db.session.query(Business.id, Business.name).all())
    items = []
    for call in query.order_by(CallLog.start_time.desc()).limit(2000).all():
        if platform_ops.problem_reasons(call):
            items.append(_call_row(call, names))
        if len(items) >= 200:
            break
    return success({"items": items, "labels": platform_ops.PROBLEM_LABELS})


@bp.get("/calls/<int:call_id>")
@require_platform_admin
def get_call(call_id):
    call = db.session.get(CallLog, call_id)
    if not call:
        return error("Llamada no encontrada.", 404)
    names = {call.business_id: call.business.name}
    return success(
        {
            **_call_row(call, names),
            "end_time": serialize_value(call.end_time),
            "transcript": call.transcript,
            "confidence": float(call.confidence) if call.confidence is not None else None,
            "order_id": call.order.id if call.order else None,
            "tool_calls": [
                {"tool_name": item.tool_name, "payload": item.payload, "created_at": serialize_value(item.created_at)}
                for item in sorted(call.tool_calls, key=lambda item: item.id)
            ],
        }
    )


@bp.get("/alerts")
@require_platform_admin
def list_alerts():
    now = datetime.now(timezone.utc)
    names = dict(db.session.query(Business.id, Business.name).all())
    month_calls = CallLog.query.options(selectinload(CallLog.error_flags)).filter(CallLog.start_time >= now - timedelta(days=15)).all()
    recent = [call for call in month_calls if call.start_time.replace(tzinfo=call.start_time.tzinfo or timezone.utc) >= now - timedelta(days=2)]
    week = [call for call in month_calls if call.start_time.replace(tzinfo=call.start_time.tzinfo or timezone.utc) >= now - timedelta(days=7)]
    alerts = (
        platform_ops.cost_alerts(month_calls, usd_mxn=float(rate_for_month(current_month())))
        + platform_ops.repeat_caller_alerts(recent, current_app.config["ALERT_SAME_NUMBER_PER_DAY"])
        + platform_ops.max_duration_alerts(week)
    )
    for alert in alerts:
        alert["business_name"] = names.get(alert["business_id"], "")
    alerts.sort(key=lambda item: item["date"], reverse=True)
    return success({"items": alerts})


# --- Enter as the client -------------------------------------------------------------


@bp.post("/businesses/<int:business_id>/impersonate")
@require_platform_admin
def impersonate(business_id):
    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    record_admin_access(g.current_user, business)
    data = business.to_dict()
    data["role"] = "owner"
    return success(data)


# --- Bot prompt -----------------------------------------------------------------------


@bp.get("/businesses/<int:business_id>/prompt")
@require_platform_admin
def get_prompt(business_id):
    from app.services.voice_runtime import build_gemini_system_prompt

    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    return success(
        {
            "prompt": build_gemini_system_prompt(business),
            "special_instructions": business.bot_config.special_instructions if business.bot_config else None,
        }
    )


@bp.put("/businesses/<int:business_id>/prompt")
@require_platform_admin
def update_prompt(business_id):
    from app.services.voice_runtime import build_gemini_system_prompt

    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    value = (request.get_json(silent=True) or {}).get("special_instructions")
    if value is not None and not isinstance(value, str):
        return error("special_instructions debe ser texto.", 400)
    value = (value or "").strip()
    if len(value) > 4000:
        return error("Máximo 4000 caracteres.", 400)
    bot = business.bot_config or BotConfig(business_id=business.id)
    bot.special_instructions = value or None
    db.session.add(bot)
    db.session.commit()
    db.session.refresh(business)
    return success({"prompt": build_gemini_system_prompt(business), "special_instructions": bot.special_instructions})


# --- Templates by restaurant type -----------------------------------------------------------


@bp.get("/templates")
@require_platform_admin
def list_templates():
    from app.services.business_templates import template_list

    return success(template_list())


@bp.post("/businesses/<int:business_id>/template")
@require_platform_admin
def apply_business_template(business_id):
    from app.services.business_templates import apply_template

    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    try:
        apply_template(business, str((request.get_json(silent=True) or {}).get("template") or ""))
    except ValueError as exc:
        db.session.rollback()
        return error(str(exc), 400)
    db.session.commit()
    return success({"id": business.id}, "Plantilla aplicada")


# --- Phone numbers ------------------------------------------------------------------------


def _number_payload(business) -> dict:
    return {"id": business.id, "twilio_phone_number": business.twilio_phone_number}


@bp.put("/businesses/<int:business_id>/twilio-number")
@require_platform_admin
def assign_number(business_id):
    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    try:
        number = _e164_or_none((request.get_json(silent=True) or {}).get("phone_number"), "phone_number")
    except ValueError as exc:
        return error(str(exc), 400)
    if not _twilio_number_is_available(number, business.id):
        return error("Ese número ya es de otro negocio.", 409)
    business.twilio_phone_number = number
    db.session.commit()
    return success(_number_payload(business))


@bp.post("/businesses/<int:business_id>/demo-number")
@require_platform_admin
def use_demo_number(business_id):
    """Moves the demo number to this business in one transaction; whoever had it loses it."""
    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    demo = current_app.config.get("DEMO_TWILIO_NUMBER")
    if not demo:
        return error("DEMO_TWILIO_NUMBER no está configurado.", 400)
    try:
        if business.twilio_phone_number and business.twilio_phone_number != demo:
            return error("El negocio ya tiene su propio número.", 409)
        previous = Business.query.filter(Business.twilio_phone_number == demo, Business.id != business.id).with_for_update().all()
        for item in previous:
            item.twilio_phone_number = None
        db.session.flush()
        business.twilio_phone_number = demo
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return success({**_number_payload(business), "taken_from": [item.name for item in previous]})


@bp.get("/twilio/numbers")
@require_platform_admin
def search_twilio_numbers():
    from app.services.twilio_numbers import search_numbers

    country = (request.args.get("country") or "MX").upper()[:2]
    area_code = "".join(ch for ch in request.args.get("area_code", "") if ch.isdigit())[:4] or None
    try:
        return success(search_numbers(country, area_code))
    except Exception as exc:
        current_app.logger.warning("Twilio number search failed: %s", exc)
        return error(f"Twilio no respondió: {exc}", 502)


@bp.post("/businesses/<int:business_id>/twilio-number/buy")
@require_platform_admin
def buy_twilio_number(business_id):
    from app.services.twilio_numbers import buy_number

    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    data = request.get_json(silent=True) or {}
    if data.get("confirm") is not True:
        return error("Confirma la compra.", 400)
    if business.twilio_phone_number:
        return error("El negocio ya tiene número.", 409)
    try:
        number = _e164_or_none(data.get("phone_number"), "phone_number")
    except ValueError as exc:
        return error(str(exc), 400)
    if not number or not _twilio_number_is_available(number):
        return error("Número inválido o ya asignado.", 409)
    try:
        bought = buy_number(number)
    except Exception as exc:
        current_app.logger.warning("Twilio purchase failed for %s: %s", number, exc)
        return error(f"Twilio no compró el número: {exc}", 502)
    business.twilio_phone_number = bought
    db.session.commit()
    current_app.logger.info("Number %s bought for business %s by %s", bought, business.id, g.current_user.email)
    return success(_number_payload(business), "Número comprado", 201)


@bp.post("/businesses/<int:business_id>/twilio-number/release")
@require_platform_admin
def release_twilio_number(business_id):
    from app.services.twilio_numbers import release_number

    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    data = request.get_json(silent=True) or {}
    if data.get("confirm") is not True:
        return error("Confirma la baja del número.", 400)
    number = business.twilio_phone_number
    if not number:
        return error("El negocio no tiene número.", 400)
    released = False
    if number != current_app.config.get("DEMO_TWILIO_NUMBER") and data.get("release_in_twilio", True):
        try:
            released = release_number(number)
        except Exception as exc:
            current_app.logger.warning("Twilio release failed for %s: %s", number, exc)
            return error(f"Twilio no liberó el número: {exc}", 502)
    business.twilio_phone_number = None
    db.session.commit()
    current_app.logger.info("Number %s removed from business %s by %s", number, business.id, g.current_user.email)
    return success({**_number_payload(business), "released": released})


# --- Menu import from photo/PDF --------------------------------------------------------------

MENU_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "application/pdf"}


@bp.post("/businesses/<int:business_id>/menu-import")
@require_platform_admin
def preview_menu_import(business_id):
    from app.services.gemini_text import extract_menu

    if not _get_business(business_id):
        return error("Business not found", 404)
    upload = request.files.get("file")
    if not upload or upload.mimetype not in MENU_MIME_TYPES:
        return error("Sube una foto (JPG, PNG, WEBP) o un PDF.", 400)
    data = upload.read()
    if not data:
        return error("El archivo está vacío.", 400)
    try:
        menu = extract_menu(data, upload.mimetype)
    except Exception as exc:
        current_app.logger.warning("Menu import failed: %s", exc)
        return error("No pudimos leer el menú. Prueba con otra foto.", 502)
    return success(menu)


@bp.post("/businesses/<int:business_id>/menu-import/apply")
@require_platform_admin
def apply_menu_import(business_id):
    from app.services.gemini_text import create_menu

    business = _get_business(business_id)
    if not business:
        return error("Business not found", 404)
    created = create_menu(business, request.get_json(silent=True) or {})
    return success(created, "Menú creado", 201)
