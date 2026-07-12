from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple
import threading
import time


_LOCK = threading.Lock()


@dataclass(frozen=True)
class VisionCacheKey:
    date: str
    limit: int


_CACHE: Dict[VisionCacheKey, Dict[str, Any]] = {}


def get_cached(date: str, limit: int) -> Optional[Dict[str, Any]]:
    with _LOCK:
        return _CACHE.get(VisionCacheKey(date=date, limit=int(limit)))


def set_cached(date: str, limit: int, value: Dict[str, Any]) -> None:
    with _LOCK:
        v = dict(value)
        v["_cached_at_ts"] = time.time()
        _CACHE[VisionCacheKey(date=date, limit=int(limit))] = v


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


def cache_stats() -> Dict[str, Any]:
    with _LOCK:
        keys = [{"date": k.date, "limit": k.limit} for k in _CACHE.keys()]
        return {"size": len(_CACHE), "keys": keys}
