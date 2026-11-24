import hashlib
import secrets

from flask import current_app, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.extensions import db
from app.models import Business, BusinessSetting, BusinessUser, User
from app.models.enums import BusinessRole

SETUP_SALT = "password-setup"
SETUP_MAX_AGE_SECONDS = 72 * 3600


def create_business_with_owner(user, business_name, email):
    """Same defaults as public sign-up: business + empty settings + OWNER membership."""
    business = Business(name=business_name, email=email)
    business.settings = BusinessSetting()
    db.session.add(business)
    db.session.flush()
    membership = BusinessUser(business_id=business.id, user_id=user.id, role=BusinessRole.OWNER)
    db.session.add(membership)
    return business, membership


def set_unusable_password(user) -> None:
    # No '$' separator: werkzeug's check_password_hash always returns False for it.
    user.password_hash = "!" + secrets.token_hex(24)


def has_usable_password(user) -> bool:
    return not (user.password_hash or "!").startswith("!")


def _serializer(secret_key=None):
    return URLSafeTimedSerializer(secret_key or current_app.config["SECRET_KEY"], salt=SETUP_SALT)


def _fingerprint(user) -> str:
    return hashlib.sha256((user.password_hash or "").encode()).hexdigest()[:16]


def make_setup_token(user, secret_key=None) -> str:
    # The hash fingerprint makes the token die as soon as the password changes.
    return _serializer(secret_key).dumps({"uid": user.id, "fp": _fingerprint(user)})


def verify_setup_token(token, max_age=SETUP_MAX_AGE_SECONDS, secret_key=None, load_user=None):
    """Return the User the token belongs to, or None if invalid, expired or already used."""
    if not token or not isinstance(token, str):
        return None
    try:
        data = _serializer(secret_key).loads(token, max_age=max_age)
    except (SignatureExpired, BadSignature):
        return None
    if not isinstance(data, dict):
        return None
    user = (load_user or (lambda uid: db.session.get(User, uid)))(data.get("uid"))
    if not user or not user.is_active or data.get("fp") != _fingerprint(user):
        return None
    return user


def setup_url(user) -> str:
    base = current_app.config.get("FRONTEND_BASE_URL") or current_app.config.get("PUBLIC_BASE_URL")
    if not base:
        base = request.host_url
    return f"{base.rstrip('/')}/set-password?token={make_setup_token(user)}"
