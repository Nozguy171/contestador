import time
from datetime import datetime, timezone

from flask import Blueprint, current_app, g, request
from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models import BusinessUser, User
from app.services.accounts import create_business_with_owner, verify_setup_token
from app.utils.auth import is_platform_admin, platform_contact, require_auth
from app.utils.responses import error, success

bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")


@bp.post("/register")
def register():
    if not current_app.config.get("REGISTER_OPEN", True):
        return error("Registration is disabled", 403)

    data = request.get_json(silent=True) or {}
    first_name = (data.get("first_name") or "").strip()
    last_name = (data.get("last_name") or "").strip()
    name = (data.get("name") or "").strip()
    business_name = (data.get("business_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    accepted_terms = bool(data.get("accepted_terms"))

    full_name = name or " ".join(part for part in [first_name, last_name] if part).strip()

    if not full_name or not business_name or not email or not password:
        return error("name, business_name, email and password are required", 400)

    if len(password) < 8:
        return error("Password must contain at least 8 characters", 400)

    if not accepted_terms:
        return error("Terms must be accepted", 400)

    if User.query.filter_by(email=email).first():
        return error("Email already in use", 409)

    user = User(
        name=full_name,
        first_name=first_name or full_name,
        last_name=last_name or None,
        email=email,
        is_active=True,
        terms_accepted_at=datetime.now(timezone.utc),
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    business, membership = create_business_with_owner(user, business_name, email)
    businesses = [{**business.to_dict(), "role": membership.role.value}]

    db.session.commit()

    token = create_access_token(identity=str(user.id))
    return success(
        {
            "access_token": token,
            "user": user.to_dict(exclude=["password_hash"]),
            "businesses": businesses,
        },
        "User created",
        201,
    )


@bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    user = User.query.filter_by(email=email).first()
    if not user or not user.is_active or not user.check_password(password):
        return error("Invalid credentials", 401)

    contact = platform_contact()
    businesses = [
        {
            **membership.business.to_dict(),
            "role": membership.role.value,
            "blocked_contact": contact,
        }
        for membership in user.memberships
    ]
    token = create_access_token(identity=str(user.id))
    return success(
        {
            "access_token": token,
            "user": {**user.to_dict(exclude=["password_hash"]), "is_platform_admin": is_platform_admin(user)},
            "businesses": businesses,
        },
        "Login successful",
    )


@bp.get("/me")
@require_auth
def me():
    user = g.current_user
    memberships = BusinessUser.query.filter_by(user_id=user.id).all()
    contact = platform_contact()
    businesses = [
        {
            **membership.business.to_dict(),
            "role": membership.role.value,
            "blocked_contact": contact,
        }
        for membership in memberships
    ]
    return success(
        {
            "user": {**user.to_dict(exclude=["password_hash"]), "is_platform_admin": is_platform_admin(user)},
            "businesses": businesses,
        }
    )


# shortcut: in-process per-IP counter, resets on restart and is per worker; move to Redis if abused.
_SETUP_ATTEMPTS: dict[str, list[float]] = {}
_SETUP_WINDOW_SECONDS = 600
_SETUP_MAX_ATTEMPTS = 20


def _setup_rate_limited() -> bool:
    now = time.monotonic()
    key = request.remote_addr or "unknown"
    recent = [stamp for stamp in _SETUP_ATTEMPTS.get(key, []) if now - stamp < _SETUP_WINDOW_SECONDS]
    recent.append(now)
    _SETUP_ATTEMPTS[key] = recent
    return len(recent) > _SETUP_MAX_ATTEMPTS


@bp.get("/password-setup")
def check_password_setup():
    if _setup_rate_limited():
        return error("Too many attempts", 429)
    user = verify_setup_token(request.args.get("token"))
    if not user:
        return error("Invalid or expired link", 400)
    return success({"email": user.email, "name": user.name})


@bp.post("/password-setup")
def complete_password_setup():
    if _setup_rate_limited():
        return error("Too many attempts", 429)
    data = request.get_json(silent=True) or {}
    user = verify_setup_token(data.get("token"))
    if not user:
        return error("Invalid or expired link", 400)
    password = data.get("password")
    if not isinstance(password, str) or len(password) < 8:
        return error("Password must contain at least 8 characters", 400)
    user.set_password(password)
    db.session.commit()
    return success({"ok": True}, "Password set")
