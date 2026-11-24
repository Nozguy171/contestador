from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, g, request
from sqlalchemy import func

from app.extensions import db
from app.api.businesses import _e164_or_none, _twilio_number_is_available
from app.models import Business, BusinessUser, CallLog, Order, User
from app.services.accounts import create_business_with_owner, set_unusable_password, setup_url
from app.models.enums import BusinessRole, OrderStatus
from app.services.billing import (
    month_bounds,
    previous_months,
    pricing_for,
    pricing_payload,
    summarize_calls,
    sync_twilio_costs,
)
from app.utils.auth import platform_contact, require_platform_admin
from app.utils.responses import error, success
from app.utils.serialization import serialize_value

bp = Blueprint("admin", __name__, url_prefix="/api/v1/admin")


def _calls_in(start, end, business_id=None):
    query = CallLog.query.filter(CallLog.start_time >= start, CallLog.start_time < end)
    if business_id is not None:
        query = query.filter(CallLog.business_id == business_id)
    return query.order_by(CallLog.start_time).all()


def _order_revenue(start, end, business_id=None) -> dict[int, float]:
    query = db.session.query(Order.business_id, func.coalesce(func.sum(Order.total), 0)).filter(
        Order.created_at >= start,
        Order.created_at < end,
        Order.status != OrderStatus.CANCELLED,
    )
    if business_id is not None:
        query = query.filter(Order.business_id == business_id)
    return {row[0]: float(row[1]) for row in query.group_by(Order.business_id).all()}


def _business_row(business, calls, revenue: dict[int, float]) -> tuple[dict, list]:
    pricing = pricing_for(business)
    stats = summarize_calls(calls, pricing, current_app.config["BILLING_USD_MXN"])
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
            "usd_mxn": float(config["BILLING_USD_MXN"]),
            "est_cost_per_min_usd": float(config["VOICE_EST_COST_PER_MIN_USD"]),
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

    rows = [_business_row(b, by_business[b.id], revenue)[0] for b in Business.query.order_by(Business.name).all()]
    totals = {
        "businesses": len(rows), "active": 0, "blocked": 0, "calls": 0, "minutes": 0.0, "orders": 0,
        "order_revenue_mxn": 0.0, "base_mxn": 0.0, "usage_mxn": 0.0,
        "provider_mxn": 0.0, "charge_mxn": 0.0, "margin_mxn": 0.0,
    }
    for row in rows:
        for key in ("calls", "minutes", "orders", "usage_mxn", "provider_mxn", "charge_mxn", "margin_mxn"):
            totals[key] += row["stats"][key]
        totals["order_revenue_mxn"] += row["order_revenue_mxn"]
        totals["blocked" if row["is_blocked"] else "active"] += 1
        if not row["is_blocked"]:
            totals["base_mxn"] += row["pricing"]["base_mxn"]
    totals = {key: round(value, 2) if isinstance(value, float) else value for key, value in totals.items()}
    return success({"month": month, "totals": totals, "businesses": rows})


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
    row, daily = _business_row(business, calls, _order_revenue(start, end, business.id))

    pricing = pricing_for(business)
    rate = current_app.config["BILLING_USD_MXN"]
    history = []
    for past in previous_months(month, 6):
        past_start, past_end, _ = month_bounds(past)
        past_calls = calls if past == month else _calls_in(past_start, past_end, business.id)
        stats = summarize_calls(past_calls, pricing, rate)
        history.append(
            {
                "month": past,
                "calls": stats["calls"],
                "provider_mxn": stats["provider_mxn"],
                "charge_mxn": stats["charge_mxn"],
                "margin_mxn": stats["margin_mxn"],
            }
        )

    users = [_member_payload(m) for m in sorted(business.users, key=lambda item: item.id)]
    return success({**row, "month": month, "daily": daily, "users": users, "history": history})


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
