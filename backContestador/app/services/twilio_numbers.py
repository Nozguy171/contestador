"""Search, buy and release Twilio numbers already pointed at this backend."""

from flask import current_app
from twilio.rest import Client


def _client():
    config = current_app.config
    if not config.get("TWILIO_ACCOUNT_SID") or not config.get("TWILIO_AUTH_TOKEN"):
        raise RuntimeError("Twilio no está configurado.")
    return Client(config["TWILIO_ACCOUNT_SID"], config["TWILIO_AUTH_TOKEN"])


def webhook_urls() -> dict:
    config = current_app.config
    base = config["PUBLIC_BASE_URL"]
    return {
        "voice_url": f"{base}{config['VOICE_WEBHOOK_PATH']}",
        "status_callback": config.get("TWILIO_STATUS_CALLBACK_URL") or f"{base}{config['VOICE_STATUS_PATH']}",
    }


def search_numbers(country: str = "MX", area_code: str | None = None, contains: str | None = None, limit: int = 10) -> list[dict]:
    filters = {"voice_enabled": True, "limit": limit}
    if area_code:
        filters["area_code"] = area_code
    if contains:
        filters["contains"] = contains
    rows = _client().available_phone_numbers(country).local.list(**filters)
    return [
        {"phone_number": row.phone_number, "friendly_name": row.friendly_name, "locality": row.locality, "region": row.region}
        for row in rows
    ]


def buy_number(phone_number: str) -> str:
    urls = webhook_urls()
    number = _client().incoming_phone_numbers.create(
        phone_number=phone_number,
        voice_url=urls["voice_url"],
        voice_method="POST",
        status_callback=urls["status_callback"],
        status_callback_method="POST",
    )
    return number.phone_number


def release_number(phone_number: str) -> bool:
    client = _client()
    matches = client.incoming_phone_numbers.list(phone_number=phone_number, limit=1)
    if not matches:
        return False
    client.incoming_phone_numbers(matches[0].sid).delete()
    return True
