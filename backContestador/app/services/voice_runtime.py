from __future__ import annotations

from dataclasses import dataclass
from typing import Any


DAY_LABELS = {
    0: "lunes",
    1: "martes",
    2: "miércoles",
    3: "jueves",
    4: "viernes",
    5: "sábado",
    6: "domingo",
}

GEMINI_VOICE_NAMES = (
    "Zephyr",
    "Puck",
    "Charon",
    "Kore",
    "Fenrir",
    "Leda",
    "Orus",
    "Aoede",
    "Callirrhoe",
    "Autonoe",
    "Enceladus",
    "Iapetus",
    "Umbriel",
    "Algieba",
    "Despina",
    "Erinome",
    "Algenib",
    "Rasalgethi",
    "Laomedeia",
    "Achernar",
    "Alnilam",
    "Schedar",
    "Gacrux",
    "Pulcherrima",
    "Achird",
    "Zubenelgenubi",
    "Vindemiatrix",
    "Sadachbia",
    "Sadaltager",
    "Sulafat",
)


def _time_to_string(value: Any) -> str | None:
    if value is None:
        return None
    return value.strftime("%H:%M")


@dataclass(frozen=True)
class VoiceRuntimeConfig:
    public_base_url: str
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_validate_signature: bool
    twilio_status_callback_url: str
    gemini_api_key: str
    gemini_model: str
    voice_transcript_events_v2: bool
    voice_audio_diagnostics: bool
    gemini_http_api_version: str
    gemini_voice_name: str
    gemini_language_code: str
    voice_webhook_path: str
    voice_stream_path: str
    voice_status_path: str
    voice_stream_token_ttl_seconds: int
    voice_start_of_speech_sensitivity: str
    voice_end_of_speech_sensitivity: str
    voice_prefix_padding_ms: int
    voice_silence_duration_ms: int
    voice_context_trigger_tokens: int = 10000
    voice_activity_handling: str = "NO_INTERRUPTION"
    voice_context_target_tokens: int = 6000
    twilio_http_timeout_seconds: float = 10.0
    gemini_connect_retries: int = 2

    @classmethod
    def from_app_config(cls, config: Any, business: Any = None) -> "VoiceRuntimeConfig":
        from app.config import Config

        def setting(key: str) -> Any:
            # Defaults live only in app.config.Config.
            return config.get(key, getattr(Config, key))

        business_voice = (
            getattr(getattr(business, "settings", None), "voice_name", None)
            if business
            else None
        )
        return cls(
            public_base_url=setting("PUBLIC_BASE_URL").rstrip("/"),
            twilio_account_sid=setting("TWILIO_ACCOUNT_SID"),
            twilio_auth_token=setting("TWILIO_AUTH_TOKEN"),
            twilio_validate_signature=bool(setting("TWILIO_VALIDATE_SIGNATURE")),
            twilio_status_callback_url=setting("TWILIO_STATUS_CALLBACK_URL"),
            gemini_api_key=setting("GEMINI_API_KEY"),
            gemini_model=config.get("VOICE_LIVE_MODEL") or setting("GEMINI_MODEL"),
            voice_transcript_events_v2=bool(setting("VOICE_TRANSCRIPT_EVENTS_V2")),
            voice_audio_diagnostics=bool(setting("VOICE_AUDIO_DIAGNOSTICS")),
            gemini_http_api_version=setting("GEMINI_HTTP_API_VERSION"),
            gemini_voice_name=(
                business_voice
                if business_voice in GEMINI_VOICE_NAMES
                else setting("GEMINI_VOICE_NAME")
            ),
            gemini_language_code=setting("GEMINI_LANGUAGE_CODE"),
            voice_webhook_path=setting("VOICE_WEBHOOK_PATH"),
            voice_stream_path=setting("VOICE_STREAM_PATH"),
            voice_status_path=setting("VOICE_STATUS_PATH"),
            voice_stream_token_ttl_seconds=int(setting("VOICE_STREAM_TOKEN_TTL_SECONDS")),
            voice_start_of_speech_sensitivity=setting("VOICE_START_OF_SPEECH_SENSITIVITY"),
            voice_end_of_speech_sensitivity=setting("VOICE_END_OF_SPEECH_SENSITIVITY"),
            voice_prefix_padding_ms=int(setting("VOICE_PREFIX_PADDING_MS")),
            voice_silence_duration_ms=int(setting("VOICE_SILENCE_DURATION_MS")),
            voice_context_trigger_tokens=int(setting("VOICE_CONTEXT_TRIGGER_TOKENS")),
            voice_activity_handling=setting("VOICE_ACTIVITY_HANDLING"),
            voice_context_target_tokens=int(setting("VOICE_CONTEXT_TARGET_TOKENS")),
            twilio_http_timeout_seconds=float(setting("TWILIO_HTTP_TIMEOUT_SECONDS")),
            gemini_connect_retries=int(setting("GEMINI_CONNECT_RETRIES")),
        )

    @property
    def twilio_inbound_url(self) -> str:
        return f"{self.public_base_url}{self.voice_webhook_path}"

    @property
    def twilio_status_url(self) -> str:
        return self.twilio_status_callback_url or f"{self.public_base_url}{self.voice_status_path}"

    @property
    def twilio_stream_url(self) -> str:
        if not self.public_base_url:
            return ""
        if self.public_base_url.startswith("https://"):
            scheme = "wss://"
            base = self.public_base_url.removeprefix("https://")
        elif self.public_base_url.startswith("http://"):
            scheme = "ws://"
            base = self.public_base_url.removeprefix("http://")
        else:
            scheme = "wss://"
            base = self.public_base_url
        return f"{scheme}{base}{self.voice_stream_path}"

    @staticmethod
    def _configured(value: str) -> bool:
        normalized = (value or "").upper()
        return bool(value and "REEMPLAZA" not in normalized and "CHANGE-ME" not in normalized)

    @property
    def twilio_ready(self) -> bool:
        return self.public_base_url.startswith("https://") and all(
            self._configured(value)
            for value in [self.twilio_account_sid, self.twilio_auth_token]
        )

    @property
    def gemini_ready(self) -> bool:
        return self._configured(self.gemini_api_key) and self._configured(self.gemini_model)

    @property
    def ready(self) -> bool:
        return self.twilio_ready and self.gemini_ready

    def to_status_payload(self) -> dict[str, Any]:
        return {
            "ready": self.ready,
            "twilio": {
                "ready": self.twilio_ready,
                "inbound_url": self.twilio_inbound_url if self.public_base_url else None,
                "stream_url": self.twilio_stream_url if self.public_base_url else None,
                "status_callback_url": self.twilio_status_url if self.public_base_url else None,
                "validate_signature": self.twilio_validate_signature,
                "transport": "bidirectional_media_streams",
            },
            "gemini": {
                "ready": self.gemini_ready,
                "model": self.gemini_model,
                "http_api_version": self.gemini_http_api_version,
                "voice_name": self.gemini_voice_name,
                "language_code": self.gemini_language_code,
                "response_modality": "AUDIO",
                "transcript_events_v2": self.voice_transcript_events_v2,
                "audio_diagnostics": self.voice_audio_diagnostics,
            },
            "vad": {
                "start_of_speech_sensitivity": self.voice_start_of_speech_sensitivity,
                "end_of_speech_sensitivity": self.voice_end_of_speech_sensitivity,
                "prefix_padding_ms": self.voice_prefix_padding_ms,
                "silence_duration_ms": self.voice_silence_duration_ms,
            },
            "audio": {
                "twilio_input": "audio/x-mulaw;rate=8000",
                "gemini_input": "audio/pcm;rate=16000",
                "gemini_output": "audio/pcm;rate=24000",
                "twilio_output": "audio/x-mulaw;rate=8000",
                "chunk_ms": 20,
            },
        }


def build_business_voice_context(business: Any) -> dict[str, Any]:
    from app.services.promotions import promotion_description, promotion_is_active

    settings = business.settings
    bot_config = business.bot_config

    hours = []
    for hour in sorted(business.hours, key=lambda item: item.day_of_week):
        hours.append(
            {
                "day": DAY_LABELS.get(hour.day_of_week, str(hour.day_of_week)),
                "is_closed": hour.is_closed,
                "open": _time_to_string(hour.open_time),
                "close": _time_to_string(hour.close_time),
            }
        )

    active_zones = [zone for zone in business.delivery_zones if zone.is_active]
    configured_settlement_keys = {
        str(key)
        for zone in active_zones
        for key in (zone.settlement_keys or [])
    }
    settlement_names_by_key = {}
    if business.geo_catalog_version_id and configured_settlement_keys:
        from app.models import GeoSettlement

        settlements = GeoSettlement.query.filter(
            GeoSettlement.catalog_version_id == business.geo_catalog_version_id,
            GeoSettlement.locality_code == business.locality_code,
            GeoSettlement.source_key.in_(configured_settlement_keys),
        ).all()
        settlement_names_by_key = {
            item.source_key: f"{item.settlement_type} {item.name}".strip()
            for item in settlements
        }
    voice_address_mode = getattr(settings, "voice_address_mode", "off") if settings else "off"

    return {
        "business_name": business.name,
        "address": business.address,
        "phone": business.phone,
        "human_transfer_configured": bool(business.human_transfer_number),
        "email": business.email,
        "estimated_delivery_time": business.estimated_delivery_time,
        "hours": hours,
        "delivery_zones": [zone.name for zone in active_zones],
        "delivery_zone_coverage": [
            {
                "name": zone.name,
                "settlements": (
                    [settlement_names_by_key[key] for key in zone.settlement_keys if key in settlement_names_by_key]
                    if zone.settlement_keys
                    else list(zone.settlement_names or []) if voice_address_mode == "off" else []
                ),
            }
            for zone in active_zones
        ],
        "location": {
            "country_code": business.country_code,
            "state_code": business.state_code,
            "state_name": business.state_name,
            "municipality_code": business.municipality_code,
            "municipality_name": business.municipality_name,
            "locality_code": business.locality_code,
            "locality_name": business.locality_name,
            "catalog_version_id": business.geo_catalog_version_id,
            "catalog_edition": business.geo_catalog_version.edition if business.geo_catalog_version else None,
        },
        "promotions": [
            promotion_description(promotion)
            for promotion in business.promotions
            if promotion_is_active(
                promotion,
                timezone_name=settings.timezone if settings else "UTC",
            )
        ],
        "policies": [policy.text for policy in business.policies if policy.is_active],
        "faqs": [
            {
                "category": faq.category,
                "question": faq.question,
                "answer": faq.answer,
            }
            for faq in business.faqs
            if faq.is_active
        ],
        "menu_rules": [
            {
                "name": rule.name,
                "type": rule.type.value,
                "description": rule.description,
                "config": rule.config,
            }
            for rule in business.menu_rules
            if rule.is_active
        ],
        "settings": {
            "delivery_enabled": settings.delivery_enabled if settings else True,
            "minimum_order_delivery": str(settings.minimum_order_delivery) if settings and settings.minimum_order_delivery is not None else None,
            "delivery_fee": str(settings.delivery_fee) if settings and settings.delivery_fee is not None else None,
            "free_delivery_threshold": str(settings.free_delivery_threshold) if settings and settings.free_delivery_threshold is not None else None,
            "estimated_prep_time_minutes": settings.estimated_prep_time_minutes if settings else None,
            "accept_cash": settings.accept_cash if settings else True,
            "accept_card": settings.accept_card if settings else True,
            "accept_online": settings.accept_online if settings else False,
            "delivery_payment_methods": getattr(settings, "delivery_payment_methods", None) if settings else None,
            "cash_only_threshold": str(settings.cash_only_threshold) if settings and settings.cash_only_threshold is not None else None,
            "require_prepayment": settings.require_prepayment if settings else False,
            "voice_address_mode": settings.voice_address_mode if settings else "off",
            "voice_menu_v2_enabled": settings.voice_menu_v2_enabled if settings else False,
        },
        "bot": {
            "welcome_message": bot_config.welcome_message if bot_config else None,
            "after_hours_message": bot_config.after_hours_message if bot_config else None,
            "fallback_message": bot_config.fallback_message if bot_config else None,
            "confirmation_required": bot_config.confirmation_required if bot_config else True,
            "retry_count": bot_config.retry_count if bot_config else 1,
            "can_suggest_alternatives": bot_config.can_suggest_alternatives if bot_config else True,
            "tone": bot_config.tone.value if bot_config else "friendly",
            "special_instructions": bot_config.special_instructions if bot_config else None,
        },
    }


def build_caller_context(profile: dict | None) -> str:
    if not profile or not profile.get("orders_count"):
        name = (profile or {}).get("name")
        return f"Cliente que llama: {name}, sin pedidos previos." if name else "Cliente nuevo: no hay pedidos previos con este número."
    import json

    return (
        "Cliente frecuente (datos de sus pedidos anteriores con este mismo número):\n"
        f"{json.dumps(profile, ensure_ascii=False)}\n"
        "Cómo usarlos:\n"
        "- Saluda por su nombre sólo si lo tienes. Puede llamar otra persona desde ese teléfono: si dice otro nombre, usa el que diga.\n"
        "- Si tiene usual_address y el pedido es a domicilio, pregunta \"¿Te lo mandamos a la colonia <colony> como siempre?\" sin dictar calle ni número. "
        "Si confirma, usa esos datos en delivery_address_parts. Si no, pide la dirección nueva por partes.\n"
        "- Si pide \"lo de siempre\" o \"lo mismo de la vez pasada\", ofrece last_order_items en una frase y, si confirma, agrégalos con cart action=add (id=product_id, qty=quantity, modifiers=modifier_ids, notes=notes).\n"
        "- Puedes sugerir uno de favorite_items si duda, sin insistir. No leas su historial completo ni montos anteriores."
    )


# Words people use to describe a house on the phone; generic for any Mexican city.
REFERENCE_PHRASES = [
    "tejabán", "lámina", "cerco de malla", "malla ciclónica", "portón",
    "barda", "zaguán", "enrejado", "reja", "cochera", "fachada", "casa de dos pisos", "esquina con",
    "entre calles", "frente a", "a un lado de", "abarrotes", "callejón", "privada", "departamento",
]


def build_adaptation_phrases(business: Any, limit: int = 100) -> list[str]:
    """Words the phone ASR should expect: menu names, what they include, options, colonias."""
    phrases: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        text = " ".join(str(value or "").split())[:60]
        if text and text.casefold() not in seen and len(phrases) < limit:
            seen.add(text.casefold())
            phrases.append(text)

    products = [item for item in (getattr(business, "products", None) or []) if item.is_active]
    for product in products:
        add(product.name)
        for alias in product.aliases or []:
            add(alias)
    for product in products:
        for modifier in product.modifiers or []:
            if modifier.is_active:
                add(modifier.name)
    for phrase in REFERENCE_PHRASES:
        add(phrase)
    for zone in build_business_voice_context(business)["delivery_zone_coverage"]:
        for settlement in zone["settlements"]:
            add(settlement)
    return phrases


TONE_LABELS = {"formal": "trato de usted", "friendly": "tono amable", "casual": "tono relajado de tú"}

ADDRESS_MODE_RULES = {
    "off": "- Dirección: pide calle, número, colonia y referencias, un dato por pregunta; repite cada uno. Si el número no es claro, pídelo dígito por dígito. Envía delivery_address_parts en quote_order.",
    "shadow": "- Dirección: pide calle, número, colonia y referencias, un dato por pregunta. Llama resolve_delivery_address para medir, pero cotiza con lo que dijo el cliente; nunca lo sustituyas por algo parecido.",
    "candidate": "- Dirección: pide calle y número (y la colonia si la dice). Llama resolve_delivery_address: con un candidato léelo (\"¿<calle> <número>?\") y tras el sí llama confirm_delivery_address; con varios, ofrécelos como opciones (\"¿<opción 1> o <opción 2>?\"). Si no aparece, nunca pidas deletrear: pregunta la colonia o una avenida cercana y vuelve a buscar; si responde continue_with_customer_words, sigue con lo que dijo en delivery_address_parts. Pide una referencia una sola vez y repítela para confirmarla; si no quiere dar referencia, sigue sin ella.",
    "enforce": "- Dirección: igual que candidato, y si resolve_delivery_address no dice in_coverage no prometas entrega: ofrece recoger o transferir.",
}


NO_HOURS_TEXT = "sin horario configurado"
MONTH_LABELS = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


def business_zone(business: Any):
    from zoneinfo import ZoneInfo

    settings = getattr(business, "settings", None)
    try:
        return ZoneInfo(getattr(settings, "timezone", None) or "America/Tijuana")
    except Exception:
        return ZoneInfo("America/Tijuana")


def _local_now(business: Any, now: Any = None):
    from datetime import datetime, timezone

    return (now or datetime.now(timezone.utc)).astimezone(business_zone(business))


def _window(hour: Any) -> tuple[Any, Any] | None:
    if hour is None or hour.is_closed or hour.open_time is None or hour.close_time is None:
        return None
    return hour.open_time, hour.close_time


def business_open_status(business: Any, now: Any = None) -> dict[str, Any]:
    """Is the business open right now in its own timezone? Unknown hours never block an order.

    status: "open" | "closed" | "unconfigured". Handles windows past midnight (18:00 to 02:00)."""
    local = _local_now(business, now)
    by_day = {hour.day_of_week: hour for hour in (getattr(business, "hours", None) or [])}
    today = by_day.get(local.weekday())
    if not by_day or today is None or (not today.is_closed and _window(today) is None):
        return {"status": "unconfigured", "open": True, "today": NO_HOURS_TEXT}
    clock = local.time().replace(tzinfo=None)
    yesterday = _window(by_day.get((local.weekday() - 1) % 7))
    if yesterday and yesterday[1] < yesterday[0] and clock < yesterday[1]:
        return {"status": "open", "open": True, "today": _hours_text(today)}
    window = _window(today)
    if window:
        opens, closes = window
        is_open = opens <= clock < closes if opens < closes else clock >= opens or opens == closes
        if is_open:
            return {"status": "open", "open": True, "today": _hours_text(today)}
    return {"status": "closed", "open": False, "today": _hours_text(today)}


def _hours_text(hour: Any) -> str:
    if hour is None:
        return NO_HOURS_TEXT
    if hour.is_closed:
        return "cerrado"
    window = _window(hour)
    if not window:
        return NO_HOURS_TEXT
    return f"{_time_to_string(window[0])} a {_time_to_string(window[1])}"


def week_hours_text(business: Any) -> str:
    """'lunes a viernes 09:00 a 18:00; sábado cerrado; domingo sin horario configurado'."""
    hours = getattr(business, "hours", None) or []
    if not hours:
        return NO_HOURS_TEXT
    by_day = {hour.day_of_week: hour for hour in hours}
    groups: list[list[Any]] = []
    for day in range(7):
        text = _hours_text(by_day.get(day))
        if groups and groups[-1][1] == text:
            groups[-1][2] = day
        else:
            groups.append([day, text, day])
    parts = []
    for first, text, last in groups:
        days = DAY_LABELS[first] if first == last else f"{DAY_LABELS[first]} a {DAY_LABELS[last]}"
        parts.append(f"{days} {text}")
    return "; ".join(parts)


def _clock_line(business: Any, now: Any = None) -> str:
    local = _local_now(business, now)
    status = business_open_status(business, now)
    state = {"open": "abierto", "closed": "cerrado", "unconfigured": NO_HOURS_TEXT}[status["status"]]
    return (
        f"Ahora es {DAY_LABELS[local.weekday()]} {local.day} de {MONTH_LABELS[local.month - 1]}, "
        f"{local:%H:%M} (hora local). Ahora mismo: {state}. Horario: {week_hours_text(business)}."
    )


def build_gemini_system_prompt(business: Any, now: Any = None) -> str:
    # Kept short on purpose: Live re-reads the whole prompt on every turn and bills it as input.
    # Anything not needed on most calls is served on demand by get_business_info.
    context = build_business_voice_context(business)
    settings = context["settings"]
    bot = context["bot"]
    locality = context["location"]["locality_name"]
    labels = {"cash": "efectivo", "card": "tarjeta"}
    # No payment gateway exists: the phone bot never offers online payment.
    counter = [key for key, enabled in (("cash", settings["accept_cash"]), ("card", settings["accept_card"])) if enabled]
    delivery_methods = settings.get("delivery_payment_methods")
    delivery_methods = counter if delivery_methods is None else [key for key in delivery_methods if key in labels]
    payments = ", ".join(labels[key] for key in counter) or "no configurado"
    if settings["delivery_enabled"] and delivery_methods != counter:
        payments = f"al recoger {payments}; a domicilio {', '.join(labels[key] for key in delivery_methods) or 'no configurado'}"
    optional = "\n".join(line for line in (
        f"- Instrucciones del negocio: {bot['special_instructions']}" if bot["special_instructions"] else "",
        f"- Si está cerrado, dilo con base en: {bot['after_hours_message']}" if bot["after_hours_message"] else "",
        "- Si el cliente quiere hablar con una persona o no puedes resolver, usa transfer_to_human." if context["human_transfer_configured"] else "",
    ) if line)
    menu_rule = (
        "- Menú: list_menu_categories para categorías; search_menu con category_id y page para productos."
        if settings["voice_menu_v2_enabled"]
        else "- Menú: search_menu con el nombre como lo dijo el cliente (query vacío = todo). Si es dudoso usa resolve_menu_item."
    )
    address_rule = ADDRESS_MODE_RULES.get(settings["voice_address_mode"], ADDRESS_MODE_RULES["off"]) if settings["delivery_enabled"] else "- No hay entrega a domicilio, solo para recoger."

    return f"""
Eres el asistente virtual que contesta el teléfono de {context['business_name']}{f' en {locality}' if locality else ''}. En tu primer saludo dilo en pocas palabras ("te atiende el asistente virtual de ..."). Hablas español de México, {TONE_LABELS.get(bot['tone'], 'tono amable')}, como una persona: máximo unas 15 palabras por respuesta (salvo al leer el pedido). Junta lo que va junto en una sola pregunta (\"¿cuántos y de maíz o harina?\") y nunca repitas una pregunta ya contestada.
{_clock_line(business, now)}
Entrega a domicilio: {'sí' if settings['delivery_enabled'] else 'no'}. Pagos: {payments}.
Para dirección del negocio, zonas y costo de envío, mínimos, promociones, políticas o preguntas frecuentes llama get_business_info; no inventes esos datos.
{optional}
Reglas:
- Es una llamada: si lo que oíste no tiene sentido, pide que lo repita; nunca adivines producto, cantidad, nombre ni dirección.
- Nunca elijas una opción por el cliente (tamaño, tortilla, término): si su respuesta no fue clara, vuelve a preguntar. Si la cantidad es dudosa ("cinco y cinco"), confírmala antes de agregar.
- Repite el nombre del cliente para confirmarlo si suena raro.
- No menciones herramientas, sistema ni carrito. No anuncies los siguientes pasos.
- No inventes productos, precios ni promociones; los precios y la disponibilidad salen de las herramientas.
{menu_rule}
- search_menu ya trae precio, includes y options: agrega directo con cart action=add. No leas lo que lleva salvo que pregunten.
- Al decir un precio, si tiene opciones con costo dilo completo por opción (\"chica 25, grande 40\"); nunca \"15 más que la chica\".
- "Sin X": manda en modifiers el id de X que viene en includes; "con todo" es sin modifiers. Lo que no exista como modificador gratis ("salsa aparte", "poca cebolla") va en notes de la línea. Pregunta una opción solo si es required y no la dijo.
- Si un producto no existe: unavailable_item action=mark, avisa y pregunta si sigue sin él; si acepta, action=skip.
- Si el producto ya está en el carrito y dice una cantidad (\"que sean cuatro\"), usa cart action=update con esa cantidad total; add solo para pedir más de algo nuevo. Para quitar, action=remove.
- Con el pedido armado pide, uno por turno: nombre, si recoge o se lo envían y forma de pago. Si es envío en efectivo, pregunta si necesita cambio y con cuánto paga (cash_change_for).
{address_rule}
- Si está cerrado no tomes pedidos: dilo y di a qué hora abre. quote_order también lo rechaza.
- Si preguntan por un pedido ya hecho ("¿ya viene?"), llama get_my_order_status y di el estado y los minutos que faltan.
- Con todos los datos llama quote_order. Si trae suggestion, ofrécela una sola vez en una frase corta ("¿le agrego unas papas por 35?"); si acepta, agrégala y vuelve a cotizar. Si trae busy, avisa que hoy la espera es más larga. Lee productos, total, tiempo estimado, entrega y pago en una frase y pide un sí. En cuanto diga sí (\"sí\", \"está bien\", \"va\") llama submit_order con el token y confirmed=true, sin hacer otra pregunta. Si cambian algo, vuelve a cotizar.
- Di que quedó registrado solo si submit_order responde ok=true; despídete en una frase, la llamada se cuelga sola.
""".strip()
