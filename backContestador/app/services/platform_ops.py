"""Platform-admin views over calls: health, problem inbox, alerts, menu gaps, readiness and client ROI."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.services.billing import to_local

PROBLEM_FLAGS = {"silence_timeout", "max_call_duration", "gemini", "voice_bridge_error"}
LONG_CALL_SECONDS = 120

PROBLEM_LABELS = {
    "status": "No terminó bien",
    "transfer": "Transferida",
    "long_no_order": "Larga sin pedido",
    "rejected": "Rechazada",
    "silence_timeout": "Silencio",
    "max_call_duration": "Duración máxima",
    "gemini": "Error de Gemini",
    "voice_bridge_error": "Error de audio",
}


def _status(call) -> str:
    return getattr(call.status, "value", call.status)


def _flags(call) -> list[str]:
    return [item.flag for item in (call.error_flags or [])]


def problem_reasons(call) -> list[str]:
    reasons = []
    if _status(call) != "completed":
        reasons.append("status")
    for flag in _flags(call):
        if flag.startswith("rejected:"):
            reasons.append("rejected")
        elif flag in PROBLEM_FLAGS or flag.split(":")[0] in PROBLEM_FLAGS:
            reasons.append(flag.split(":")[0])
    if call.transfer_requested:
        reasons.append("transfer")
    if (call.duration_seconds or 0) > LONG_CALL_SECONDS and not call.resulted_in_order:
        reasons.append("long_no_order")
    return list(dict.fromkeys(reasons))


# --- Health ------------------------------------------------------------------


def health(calls, previous_calls: int, voice_enabled: bool) -> dict:
    """Traffic light per business. Score grows with every risk signal; higher means closer to churn."""
    total = len(calls)
    bad = sum(1 for call in calls if _status(call) != "completed")
    transferred = sum(1 for call in calls if call.transfer_requested)
    orders = sum(1 for call in calls if call.resulted_in_order)
    rejected = sum(1 for call in calls if any(flag.startswith("rejected:") for flag in _flags(call)))
    bad_pct = bad / total if total else 0.0
    transfer_pct = transferred / total if total else 0.0
    conversion = orders / total if total else 0.0
    drop_pct = (previous_calls - total) / previous_calls if previous_calls else 0.0

    signals = []
    score = 0
    if not voice_enabled:
        score += 3
        signals.append("Bot apagado")
    if total >= 5 and bad_pct >= 0.2:
        score += 2
        signals.append("Muchas fallidas")
    if total >= 5 and transfer_pct >= 0.3:
        score += 1
        signals.append("Muchas transferidas")
    if total >= 10 and conversion < 0.2:
        score += 1
        signals.append("Baja conversión")
    if previous_calls >= 10 and drop_pct >= 0.4:
        score += 2
        signals.append("Caen las llamadas")
    if rejected:
        score += 1
        signals.append("Rechazadas")
    level = "red" if score >= 3 else "yellow" if score >= 1 else "green"
    return {
        "level": level,
        "score": score,
        "signals": signals,
        "bad_pct": round(bad_pct, 3),
        "transfer_pct": round(transfer_pct, 3),
        "conversion": round(conversion, 3),
        "drop_pct": round(drop_pct, 3),
        "previous_calls": previous_calls,
        "rejected": rejected,
        "voice_enabled": voice_enabled,
    }


# --- Alerts ------------------------------------------------------------------


def cost_alerts(calls, days: int = 2, factor: float = 3.0, min_mxn: float = 20.0, usd_mxn: float = 18.5) -> list[dict]:
    """Days in the last `days` whose provider cost is > factor × the business's average of the other days."""
    by_business: dict[int, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for call in calls:
        day = to_local(call.start_time).date().isoformat()
        by_business[call.business_id][day] += Decimal(str(call.gemini_cost_usd or 0)) + Decimal(str(call.twilio_cost_usd or 0))
    today = to_local(datetime.now(timezone.utc)).date()
    recent = {(today - timedelta(days=offset)).isoformat() for offset in range(days)}
    alerts = []
    for business_id, per_day in by_business.items():
        for day in sorted(recent & set(per_day)):
            others = [value for key, value in per_day.items() if key not in recent]
            if not others:
                continue
            average = sum(others) / len(others)
            cost_mxn = float(per_day[day]) * usd_mxn
            if average > 0 and per_day[day] > average * Decimal(str(factor)) and cost_mxn >= min_mxn:
                alerts.append(
                    {
                        "type": "cost",
                        "business_id": business_id,
                        "date": day,
                        "cost_mxn": round(cost_mxn, 2),
                        "average_mxn": round(float(average) * usd_mxn, 2),
                    }
                )
    return alerts


def repeat_caller_alerts(calls, threshold: int) -> list[dict]:
    counts = Counter((call.business_id, call.phone_number, to_local(call.start_time).date().isoformat()) for call in calls)
    return [
        {"type": "repeat_caller", "business_id": business_id, "phone_number": phone, "date": day, "calls": count}
        for (business_id, phone, day), count in counts.items()
        if count > threshold and phone
    ]


def max_duration_alerts(calls) -> list[dict]:
    return [
        {"type": "max_duration", "business_id": call.business_id, "call_id": call.id, "date": to_local(call.start_time).date().isoformat()}
        for call in calls
        if "max_call_duration" in _flags(call)
    ]


# --- What callers ask for that is not on the menu ------------------------------


def _norm(text) -> str:
    return " ".join(str(text or "").strip().lower().split())


def menu_gaps(tool_calls) -> dict:
    """Group empty menu searches, items marked unavailable and failed tools. Returns {"missing": [...], "errors": [...]}."""
    missing: Counter = Counter()
    errors: Counter = Counter()
    for item in tool_calls:
        payload = item.payload or {}
        arguments = payload.get("arguments") or {}
        response = payload.get("response") or {}
        if not isinstance(response, dict):
            continue
        if item.tool_name == "search_menu" and response.get("ok") and not response.get("items"):
            query = _norm(response.get("not_found") or arguments.get("query"))
            if query:
                missing[query] += 1
        elif item.tool_name in {"unavailable_item", "mark_unavailable_item"} and arguments.get("action", "mark") == "mark":
            name = _norm(arguments.get("name") or arguments.get("item") or arguments.get("query"))
            if name:
                missing[name] += 1
        if response.get("ok") is False:
            errors[(item.tool_name, str(response.get("error") or "Sin mensaje")[:160])] += 1
    return {
        "missing": [{"text": text, "count": count} for text, count in missing.most_common(50)],
        "errors": [{"tool": tool, "message": message, "count": count} for (tool, message), count in errors.most_common(50)],
    }


# --- Ready to take calls -------------------------------------------------------


def readiness(business, *, active_products: int, has_password: bool, has_call: bool) -> list[dict]:
    settings = business.settings
    return [
        {"key": "number", "label": "Número asignado", "ok": bool(business.twilio_phone_number)},
        {"key": "voice", "label": "Bot encendido", "ok": bool(settings and settings.voice_enabled)},
        {"key": "products", "label": "Al menos un producto", "ok": active_products > 0},
        {"key": "hours", "label": "Horarios", "ok": any(not hour.is_closed and hour.open_time for hour in business.hours)},
        {"key": "human", "label": "Número para transferir", "ok": bool(business.human_transfer_number)},
        {"key": "password", "label": "Contraseña puesta", "ok": has_password},
        {"key": "first_call", "label": "Primera llamada", "ok": has_call},
    ]


# --- Return report for the client ------------------------------------------------


def overlapping_calls(calls) -> int:
    """Calls that were in progress while another call of the same business was also in progress."""
    spans = sorted(
        (call.start_time, call.end_time or call.start_time + timedelta(seconds=call.duration_seconds or 0), index)
        for index, call in enumerate(calls)
    )
    overlapped = set()
    for position, (start, end, index) in enumerate(spans):
        for other_start, _other_end, other_index in spans[position + 1:]:
            if other_start >= end:
                break
            overlapped.update((index, other_index))
    return len(overlapped)


def commission_pct(settings, default: float) -> float:
    """Commission the delivery apps charge this business. Read defensively: the settings field may not exist yet."""
    for name in ("app_commission_pct", "delivery_app_commission_pct"):
        value = getattr(settings, name, None)
        if value is not None:
            return float(value)
    rates = getattr(settings, "app_commissions", None) or getattr(settings, "channel_commissions", None)
    if isinstance(rates, dict):
        values = [float(value) for value in rates.values() if value not in (None, "")]
        if values:
            return max(values)
    return default


def return_report(orders, calls, commission: float) -> dict:
    sold = Decimal(0)
    upsell = Decimal(0)
    count = 0
    for order in orders:
        if _status(order) == "cancelled" or (order.source or "voice") != "voice":
            continue
        count += 1
        sold += Decimal(str(order.total or 0))
        for line in order.items:
            if getattr(line, "is_upsell", False):
                upsell += Decimal(str(line.line_total or 0))
    return {
        "voice_sales_mxn": float(sold.quantize(Decimal("0.01"))),
        "voice_orders": count,
        "simultaneous_calls": overlapping_calls(calls),
        "upsell_mxn": float(upsell.quantize(Decimal("0.01"))),
        "commission_pct": commission,
        "app_savings_mxn": float((sold * Decimal(str(commission)) / 100).quantize(Decimal("0.01"))),
    }
