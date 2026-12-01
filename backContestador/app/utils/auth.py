from functools import wraps

from flask import current_app, g, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models import AdminAccessLog, Business, BusinessUser, User
from app.models.enums import BusinessRole
from app.utils.responses import error

ROLE_RANK = {
    "viewer": 10,
    "agent": 20,
    "manager": 30,
    "admin": 40,
    "owner": 50,
}


DEFAULT_BLOCKED_MESSAGE = "Tu cuenta está suspendida."


def is_platform_admin(user, config=None) -> bool:
    config = config if config is not None else current_app.config
    return bool(user and user.email) and user.email.strip().lower() in config.get("PLATFORM_ADMIN_EMAILS", [])


def platform_contact() -> dict:
    return {"name": current_app.config["PLATFORM_CONTACT_NAME"], "phone": current_app.config["PLATFORM_CONTACT_PHONE"]}


def blocked_response(business):
    return jsonify(
        {
            "message": business.blocked_message or DEFAULT_BLOCKED_MESSAGE,
            "error": "business_blocked",
            "contact": platform_contact(),
        }
    ), 423


def record_admin_access(user, business) -> None:
    """One row per time an admin enters a client's panel; each request inside it is only logged."""
    db.session.add(AdminAccessLog(user_id=user.id, business_id=business.id, email=user.email))
    db.session.commit()
    current_app.logger.info("Platform admin %s entered business %s", user.email, business.id)


def _resolve_current_user():
    user_id = get_jwt_identity()
    if not user_id:
        return None
    return db.session.get(User, int(user_id))


def require_auth(fn):
    @jwt_required()
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _resolve_current_user()
        if not user or not user.is_active:
            return error("Unauthorized", 401)
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def require_business(min_role=None):
    def decorator(fn):
        @jwt_required()
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = _resolve_current_user()
            if not user or not user.is_active:
                return error("Unauthorized", 401)

            raw_business_id = request.headers.get("X-Business-Id") or request.args.get("business_id")
            if not raw_business_id:
                return error("X-Business-Id header is required", 400)

            try:
                business_id = int(raw_business_id)
            except ValueError:
                return error("Invalid business id", 400)

            membership = BusinessUser.query.filter_by(
                user_id=user.id,
                business_id=business_id,
            ).first()
            if not membership:
                if not is_platform_admin(user):
                    return error("Forbidden for this business", 403)
                # Platform admin opening a client's panel: temporary owner, never persisted.
                membership = BusinessUser(business_id=business_id, user_id=user.id, role=BusinessRole.OWNER)
                g.impersonating = True

            if min_role and ROLE_RANK.get(membership.role.value, 0) < ROLE_RANK.get(min_role, 0):
                return error("Insufficient permissions", 403)

            business = db.session.get(Business, business_id)
            if not business:
                return error("Business not found", 404)
            if business.is_blocked and not is_platform_admin(user):
                return blocked_response(business)

            if getattr(g, "impersonating", False):
                current_app.logger.info("Platform admin %s %s %s as business %s", user.email, request.method, request.path, business.id)
            g.current_user = user
            g.current_membership = membership
            g.current_business = business
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_platform_admin(fn):
    @jwt_required()
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = _resolve_current_user()
        if not user or not user.is_active:
            return error("Unauthorized", 401)
        if not is_platform_admin(user):
            return error("Forbidden", 403)
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper
