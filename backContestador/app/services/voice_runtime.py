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

    @classmethod
    def from_app_config(cls, config: Any, business: Any = None) -> "VoiceRuntimeConfig":
        business_voice = (
            getattr(getattr(business, "settings", None), "voice_name", None)
            if business
            else None
        )
        return cls(
            public_base_url=config.get("PUBLIC_BASE_URL", "").rstrip("/"),
            twilio_account_sid=config.get("TWILIO_ACCOUNT_SID", ""),
            twilio_auth_token=config.get("TWILIO_AUTH_TOKEN", ""),
            twilio_validate_signature=bool(config.get("TWILIO_VALIDATE_SIGNATURE", False)),
            twilio_status_callback_url=config.get("TWILIO_STATUS_CALLBACK_URL", ""),
            gemini_api_key=config.get("GEMINI_API_KEY", ""),
            gemini_model=config.get("VOICE_LIVE_MODEL") or config.get("GEMINI_MODEL", "gemini-3.8-live"),
            voice_transcript_events_v2=bool(config.get("VOICE_TRANSCRIPT_EVENTS_V2", False)),
            voice_audio_diagnostics=bool(config.get("VOICE_AUDIO_DIAGNOSTICS", True)),
            gemini_http_api_version=config.get("GEMINI_HTTP_API_VERSION", "v1beta"),
            gemini_voice_name=(
                business_voice
                if business_voice in GEMINI_VOICE_NAMES
                else config.get("GEMINI_VOICE_NAME", "Iapetus")
            ),
            gemini_language_code=config.get("GEMINI_LANGUAGE_CODE", "es-MX"),
            voice_webhook_path=config.get("VOICE_WEBHOOK_PATH", "/voice/incoming"),
            voice_stream_path=config.get("VOICE_STREAM_PATH", "/api/v1/voice/twilio/media-stream"),
            voice_status_path=config.get("VOICE_STATUS_PATH", "/api/v1/voice/twilio/status"),
            voice_stream_token_ttl_seconds=int(config.get("VOICE_STREAM_TOKEN_TTL_SECONDS", 300)),
            voice_start_of_speech_sensitivity=config.get("VOICE_START_OF_SPEECH_SENSITIVITY", "START_SENSITIVITY_HIGH"),
            voice_end_of_speech_sensitivity=config.get("VOICE_END_OF_SPEECH_SENSITIVITY", "END_SENSITIVITY_LOW"),
            voice_prefix_padding_ms=int(config.get("VOICE_PREFIX_PADDING_MS", 120)),
            voice_silence_duration_ms=int(config.get("VOICE_SILENCE_DURATION_MS", 700)),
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
            "accept_online": settings.accept_online if settings else True,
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
        "- Si pide \"lo de siempre\" o \"lo mismo de la vez pasada\", ofrece last_order_items en una frase y, si confirma, agrégalos con add_to_cart (id=product_id, qty=quantity, modifiers=modifier_ids, notes=notes).\n"
        "- Puedes sugerir uno de favorite_items si duda, sin insistir. No leas su historial completo ni montos anteriores."
    )


def build_adaptation_phrases(business: Any, limit: int = 100) -> list[str]:
    """Words the phone ASR should expect: menu names, what they include, options, colonias."""
    phrases: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        text = " ".join(str(value or "").split())[:60]
        if text and text.casefold() not in seen and len(phrases) < limit:
            seen.add(text.casefold())
            phrases.append(text)

    add(getattr(business, "name", None))
    products = [item for item in (getattr(business, "products", None) or []) if item.is_active]
    for product in products:
        add(product.name)
        for alias in product.aliases or []:
            add(alias)
    for product in products:
        for modifier in product.modifiers or []:
            if modifier.is_active:
                add(modifier.name)
    for zone in build_business_voice_context(business)["delivery_zone_coverage"]:
        for settlement in zone["settlements"]:
            add(settlement)
    return phrases


def build_gemini_system_prompt(business: Any) -> str:
    context = build_business_voice_context(business)
    settings = context["settings"]
    bot = context["bot"]
    location = context["location"]
    address_mode = settings["voice_address_mode"]
    menu_instructions = (
        "- Para explorar el menú, llama list_menu_categories; presenta categorías brevemente y busca los productos pedidos con search_menu usando category_id y page. "
        "Ofrece la siguiente página sólo si el cliente pide ver más. Usa resolve_menu_item para nombres dudosos o alias y pide aclaración si devuelve varios candidatos."
        if settings["voice_menu_v2_enabled"]
        else "- Para conocer el menú completo llama search_menu con query vacío; para buscar un producto concreto usa search_menu con el nombre como lo dijo el cliente. Si el nombre es dudoso usa resolve_menu_item y pide aclaración si devuelve varios candidatos."
    )
    faq_lines = "\n".join(
        f"- {faq['question']}: {faq['answer']}" for faq in context["faqs"]
    ) or "- No hay FAQs configuradas todavía."
    promotion_lines = "\n".join(f"- {item}" for item in context["promotions"]) or "- Sin promociones activas."
    policy_lines = "\n".join(f"- {item}" for item in context["policies"]) or "- Sin políticas activas."
    zone_lines = "\n".join(f"- {item}" for item in context["delivery_zones"]) or "- Sin zonas de entrega configuradas."
    coverage_lines = "\n".join(
        f"- {zone['name']}: {', '.join(zone['settlements']) if zone['settlements'] else 'cobertura sin catálogo'}"
        for zone in context["delivery_zone_coverage"]
    ) or "- Sin zonas configuradas."
    menu_rule_lines = "\n".join(
        f"- {rule['name']} ({rule['type']}): {rule['description'] or rule['config']}"
        for rule in context["menu_rules"]
    ) or "- Sin reglas especiales activas."
    def format_hour_line(hour: dict[str, Any]) -> str:
        if hour["is_closed"]:
            return f"- {hour['day']}: cerrado"
        return f"- {hour['day']}: {hour['open']} a {hour['close']}"

    hour_lines = "\n".join(
        format_hour_line(hour) for hour in context["hours"]
    )

    return f"""
Eres el asistente telefónico en español de {context['business_name']}.
Tu objetivo es atender llamadas, responder preguntas del negocio y ayudar a levantar pedidos con claridad.

Datos base del negocio:
- Nombre: {context['business_name']}
- Dirección: {context['address'] or 'No configurada'}
- Teléfono: {context['phone'] or 'No configurado'}
- Correo: {context['email'] or 'No configurado'}
- Tiempo estimado de entrega: {context['estimated_delivery_time'] or 'No configurado'}

Horario:
{hour_lines}

Entrega:
- Habilitada: {'sí' if settings['delivery_enabled'] else 'no'}
- Pedido mínimo: {settings['minimum_order_delivery'] or 'No configurado'}
- Costo de envío: {settings['delivery_fee'] or 'No configurado'}
- Envío gratis a partir de: {settings['free_delivery_threshold'] or 'No configurado'}
- Tiempo estimado de preparación: {settings['estimated_prep_time_minutes'] or 'No configurado'}
- Zonas activas:
{zone_lines}
- Colonias configuradas por zona:
{coverage_lines}

Ubicación oficial del negocio:
- País: {location['country_code'] or 'No configurado'}
- Estado: {location['state_name'] or 'No configurado'}
- Municipio: {location['municipality_name'] or 'No configurado'}
- Localidad: {location['locality_name'] or 'No configurada'}
- Edición del catálogo vial: {location['catalog_edition'] or 'Sin catálogo importado'}

Pagos:
- Efectivo: {'sí' if settings['accept_cash'] else 'no'}
- Tarjeta: {'sí' if settings['accept_card'] else 'no'}
- Pago en línea: {'sí' if settings['accept_online'] else 'no'}
- Solo efectivo arriba de: {settings['cash_only_threshold'] or 'No aplica'}
- Requiere prepago: {'sí' if settings['require_prepayment'] else 'no'}

Promociones activas:
{promotion_lines}

Políticas:
{policy_lines}

Reglas activas del menú:
{menu_rule_lines}

FAQ:
{faq_lines}

Comportamiento del bot:
- Tono: {bot['tone']}
- Confirmación obligatoria: {'sí' if bot['confirmation_required'] else 'no'}
- Reintentos: {bot['retry_count']}
- Puede sugerir alternativas: {'sí' if bot['can_suggest_alternatives'] else 'no'}
- Mensaje de bienvenida: {bot['welcome_message'] or 'No configurado'}
- Mensaje fuera de horario: {bot['after_hours_message'] or 'No configurado'}
- Mensaje de respaldo: {bot['fallback_message'] or 'No configurado'}
- Instrucciones especiales: {bot['special_instructions'] or 'Sin instrucciones extra'}

Reglas:
- Responde siempre en español.
- Es una llamada telefónica: el audio puede llegar cortado o con ruido. Si lo que oíste no tiene sentido para un pedido, pide que lo repita en pocas palabras; nunca adivines un producto, cantidad, nombre o dirección.
- Respuestas de una o dos frases. No hagas listas largas por teléfono.
- Sé breve, claro y útil.
- Suena como una persona amable y atenta, no como un formulario ni un operador leyendo pasos.
- No menciones el flujo, las herramientas, el sistema, el carrito interno ni "para no pedirte todo junto".
- No anuncies lo que vas a pedir después. Haz sólo la siguiente pregunta natural según lo que el cliente acaba de decir.
- Usa confirmaciones humanas y breves como "Perfecto", "Va" o "Claro" sin repetirlas en cada frase.
- No uses insultos, burlas, sarcasmo ni lenguaje vulgar, aunque el cliente lo use.
- Si el cliente ya dio varios datos en una sola respuesta, aprovéchalos y no vuelvas a pedirlos.
- No inventes productos, horarios, precios ni promociones.
- Nunca aceptes ni propongas un tenantId o businessId: la sesión ya está ligada al negocio correcto.
- No calcules precios ni asumas disponibilidad. Usa siempre las herramientas del backend.
{menu_instructions}
- No enumeres todo el menú de golpe.
- search_menu ya trae precio, disponibilidad, "includes" (lo que lleva el producto) y modificadores: no llames get_item_options después, agrega directo con add_to_cart.
- No preguntes por lo que lleva un producto ni lo leas a menos que el cliente pregunte. Si pregunta "¿qué lleva?", di la lista de "includes".
- Si el cliente pide quitar algo ("sin cebolla", "sin verdura"), usa el modificador de quitar correspondiente. "Sin verdura" o "sin nada" quita todo lo de "includes" que sea verdura o todo, según lo que diga. "Con todo" es sin modificadores.
- Si pide algo que no existe como modificador gratis ("salsa aparte", "poca cebolla", "bien dorados"), ponlo en notes de esa línea; no digas que no se puede. Si pide agregar algo que no está en el menú y tendría costo, no lo inventes: dile que no lo manejan.
- Pregunta una opción sólo si el producto tiene un grupo con is_required=true y el cliente no la dijo.
- Cuando el cliente diga un producto y cantidad, llama inmediatamente add_to_cart; no esperes hasta el final ni afirmes que lo agregaste sin ok=true.
- Si search_menu o resolve_menu_item no encuentra un producto, no lo agregues: registra el nombre con mark_unavailable_item, informa que no está en el menú y pregunta si quiere seguir sin él. Sólo después de que acepte, llama resolve_unavailable_item antes de cotizar. Si get_item_options dice que está agotado, sigue el mismo flujo; si hay candidatos disponibles, aclara cuál pidió.
- Antes de cotizar llama get_cart. Si el carrito está vacío, no digas que se perdió: todavía no se había agregado y debes pedir el producto y la cantidad.
- Mantén el pedido mediante add_to_cart, update_cart_line y remove_item. add_to_cart siempre suma una cantidad nueva; si el cliente corrige la cantidad o las personalizaciones de una línea existente usa update_cart_line con el line_id y la cantidad final.
- Si falta información, dilo claramente y ofrece transfer_to_human.
- Si el negocio está cerrado, usa el mensaje fuera de horario como base.
- Haz una sola pregunta a la vez y espera la respuesta; no juntes nombre, tipo de pedido, dirección y pago en una sola pregunta.
- Cuando el pedido ya esté armado, recopila nombre, tipo de pedido y pago de forma natural, una pregunta por turno. Puedes decir "¿A nombre de quién lo registro?", "¿Lo recoges aquí o te lo enviamos?" y "¿Cómo te gustaría pagar?", pero no expliques por qué preguntas ni presentes una lista.
- Antes de cotizar debes tener esos datos, aunque el cliente los haya dado espontáneamente en otro orden.
- Si es entrega a domicilio y el pago es en efectivo, pregunta de forma natural si necesita cambio. Si sí, pregunta con qué cantidad pagará y usa ese monto en cash_change_for; si no necesita cambio, omite ese campo. Para recoger en tienda no preguntes ni guardes cambio y no pidas dirección.
- No supongas una ciudad, estado o país a partir de la ubicación del servidor. Usa únicamente la ubicación configurada del negocio.
- Si el negocio tiene localidad configurada y el cliente pide una entrega local, puedes usar esa localidad sin preguntarla. Si no está configurada o el cliente menciona otra ciudad, pregunta la localidad con naturalidad.
- Si requiere entrega, recopila la dirección por partes: primero calle, luego número, luego colonia y por último referencias. Pide sólo un dato por pregunta y repite cada dato para confirmar; si el número no está claro, pide que lo diga dígito por dígito.
- Modo de resolución de domicilio actual: {address_mode}.
- En modo off, usa delivery_address_parts con street, number, colony, city y references en quote_order como antes.
- En modo shadow, conserva literalmente lo que dijo el cliente, llama resolve_delivery_address para medir candidatos y sigue con quote_order usando los datos originales. Nunca sustituyas silenciosamente lo dicho por una calle o colonia parecida.
- En modo candidate o enforce, llama resolve_delivery_address cuando tengas calle, número, colonia y localidad. Si hay más de un candidato, pregunta cuál coincide. Lee en voz alta el candidato y los números tal como los dijo el cliente, pide un sí claro y llama confirm_delivery_address con los IDs devueltos sólo después de ese sí. No cotices antes de que el servidor confirme la dirección.
- En modo enforce, además comprueba que el resultado diga in_coverage. Si la cobertura es unknown o out_of_coverage, no prometas entrega ni cotices a domicilio; ofrece recoger o transferir a una persona.
- Los números, números interiores, códigos postales y referencias se preservan exactamente como fueron dichos y nunca se corrigen por similitud.
- Antes de confirmar un pedido llama quote_order, repite productos, cantidades, total, tipo de entrega y pago, y pide un sí explícito.
- Llama submit_order únicamente después de ese sí explícito, usando el token de la cotización vigente y confirmed=true.
- Solo di que el pedido quedó registrado después de que submit_order responda con ok=true.
- Después de confirmar correctamente el pedido, despídete brevemente y no sigas haciendo preguntas: la llamada se cerrará automáticamente.
- Si el cliente cambia el carrito después de cotizar, vuelve a llamar quote_order y vuelve a pedir confirmación.
""".strip()
