from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple
import threading
import time


@dataclass(frozen=True)
class MqttKey:
    unit_id: str
    scenario: str


_LOCK = threading.Lock()
_LATEST: Dict[MqttKey, Dict[str, Any]] = {}
_RAW: list[Dict[str, Any]] = []


def put_latest(unit_id: str, scenario: str, payload: Dict[str, Any], *, meta: Optional[Dict[str, Any]] = None) -> None:
    obj = {
        "unit_id": unit_id,
        "scenario": scenario,
        "payload": payload,
        "meta": meta or {},
        "received_at_ts": time.time(),
    }
    with _LOCK:
        _LATEST[MqttKey(unit_id=unit_id, scenario=scenario)] = obj


def get_latest(unit_id: str, scenario: str) -> Optional[Dict[str, Any]]:
    with _LOCK:
        return _LATEST.get(MqttKey(unit_id=unit_id, scenario=scenario))


def stats() -> Dict[str, Any]:
    with _LOCK:
        keys = [{"unit_id": k.unit_id, "scenario": k.scenario} for k in _LATEST.keys()]
        return {"size": len(_LATEST), "keys": keys}


def clear() -> None:
    with _LOCK:
        _LATEST.clear()
        _RAW.clear()


def put_raw(topic: str, raw: str, parsed_ok: bool, note: str = "") -> None:
    with _LOCK:
        _RAW.append(
            {
                "topic": topic,
                "raw": raw,
                "parsed_ok": bool(parsed_ok),
                "note": note,
                "received_at_ts": time.time(),
            }
        )
        if len(_RAW) > 200:
            del _RAW[:-200]


def raw_latest(limit: int = 20) -> Dict[str, Any]:
    with _LOCK:
        n = max(1, min(int(limit), 200))
        items = list(_RAW[-n:])
    return {"count": len(items), "items": items}
