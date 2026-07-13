from __future__ import annotations

from typing import Dict, Any, List, Tuple
import time

# Simple in-memory history; replace with DB/Redis later.
ACTION_HISTORY: Dict[str, List[Dict[str, Any]]] = {}


def _eval_forbidden(expr: str, state: Dict[str, Any]) -> bool:
    allowed = {
        "temp_c": state.get("temp_c"),
        "humidity": state.get("humidity"),
        "soil_moisture": state.get("soil_moisture"),
        "co2_ppm": state.get("co2_ppm"),
        "par_umol": state.get("par_umol"),
        "photosynthesis_A": state.get("photosynthesis_A"),
    }
    return bool(eval(expr, {"__builtins__": {}}, allowed))


def clamp_args(args: Dict[str, Any], args_schema: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    warnings = []
    out = dict(args or {})
    for k, spec in (args_schema or {}).items():
        if k not in out and "default" in spec:
            out[k] = spec["default"]
            continue
        if k not in out:
            continue
        v = out[k]
        if isinstance(v, (int, float)):
            mn, mx = spec.get("min"), spec.get("max")
            if mn is not None and v < mn:
                out[k] = mn
                warnings.append(f"{k} clamped to min {mn}")
            if mx is not None and v > mx:
                out[k] = mx
                warnings.append(f"{k} clamped to max {mx}")
    return out, warnings


def check_constraints(
    unit_id: str,
    method_name: str,
    method_def: Dict[str, Any],
    state: Dict[str, Any],
    now_ts: float | None = None,
) -> Tuple[bool, str]:
    now_ts = now_ts or time.time()
    cons = method_def.get("constraints", {})
    cooldown = cons.get("cooldown_sec", 0)
    forbidden_if = cons.get("forbidden_if", [])
    mutex_with = set(cons.get("mutex_with", []))

    for expr in forbidden_if:
        if _eval_forbidden(expr, state):
            return False, f"forbidden_if triggered: {expr}"

    hist = ACTION_HISTORY.get(unit_id, [])
    for h in reversed(hist):
        if h["method_name"] == method_name and now_ts - h["ts"] < cooldown:
            return False, f"cooldown not passed: {cooldown}s"

    for h in reversed(hist[-20:]):
        if h["method_name"] in mutex_with and now_ts - h["ts"] < max(60, cooldown):
            return False, f"mutex conflict with recent {h['method_name']}"

    return True, "ok"


def record_action(unit_id: str, method_name: str, extra: Dict[str, Any] | None = None):
    ACTION_HISTORY.setdefault(unit_id, []).append({"ts": time.time(), "method_name": method_name, **(extra or {})})
    if len(ACTION_HISTORY[unit_id]) > 200:
        ACTION_HISTORY[unit_id] = ACTION_HISTORY[unit_id][-200:]
