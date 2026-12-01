import time

# shortcut: in-process counters, reset on restart and are per worker; move to Redis if abused.
_BUCKETS: dict[str, dict[str, list[float]]] = {}


def _recent(bucket: str, key: str, window_seconds: float) -> list[float]:
    store = _BUCKETS.setdefault(bucket, {})
    if len(store) > 10_000:
        store.clear()  # Bound memory under a key-spraying attack.
    now = time.monotonic()
    recent = [stamp for stamp in store.get(key, []) if now - stamp < window_seconds]
    store[key] = recent
    return recent


def hit(bucket: str, key: str, *, window_seconds: float, max_hits: int) -> bool:
    """Count one hit; True when the key went over max_hits inside the window."""
    recent = _recent(bucket, key, window_seconds)
    recent.append(time.monotonic())
    return len(recent) > max_hits


def is_limited(bucket: str, key: str, *, window_seconds: float, max_hits: int) -> bool:
    """True when the key already used max_hits inside the window (does not count a hit)."""
    return len(_recent(bucket, key, window_seconds)) >= max_hits


def reset(bucket: str, key: str) -> None:
    _BUCKETS.get(bucket, {}).pop(key, None)
