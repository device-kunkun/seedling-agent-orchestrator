from __future__ import annotations

from typing import Dict, Any, List, Tuple

LUX_PER_PPFD = 53.5


def lux_to_ppfd_umol(lux: float) -> float:
    """
    Convert illuminance (lux) to PPFD (umol m^-2 s^-1).
    User-provided coefficient: lux / PPFD = 53.5
    """
    return float(lux) / LUX_PER_PPFD


def lux_to_par_umol(lux: float) -> float:
    """Backward-compatible alias (PAR/PPFD channel for current workflow)."""
    return lux_to_ppfd_umol(lux)


def _series_items(series: Dict[str, Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any]]]:
    return sorted(series.items(), key=lambda kv: kv[0])


def build_state_from_payload(payload: Dict[str, Any], current_time: str | None = None) -> Dict[str, Any]:
    static = payload["static"]
    series = payload["series"]
    items = _series_items(series)

    if current_time is None:
        last_t, last = items[-1]
    else:
        last_t, last = current_time, series[current_time]

    temps = [v["temp_c"] for _, v in items]
    rhs = [v["rh"] for _, v in items]
    luxs = [v["lux"] for _, v in items]
    winds = [v["wind_m_s"] for _, v in items]

    max_lux_idx = max(range(len(luxs)), key=lambda i: luxs[i])
    peak_lux_time = items[max_lux_idx][0]
    peak_lux = luxs[max_lux_idx]

    ppfd_now = lux_to_ppfd_umol(last["lux"])

    state = {
        "static": static,
        "current_time": last_t,
        "temp_c": last["temp_c"],
        "humidity": last["rh"],
        "light_lux": last["lux"],
        "ppfd_umol_m2_s": ppfd_now,
        "par_umol": ppfd_now,
        "wind_m_s": last["wind_m_s"],
        "soil_temp_c": static["soil_temp_c"],
        "soil_moisture": static["soil_moisture"],
        "co2_ppm": static["co2_ppm"],
        "dli_mol_m2_d": static["dli_mol_m2_d"],
        "daily": {
            "temp_avg": sum(temps) / len(temps),
            "temp_min": min(temps),
            "temp_max": max(temps),
            "rh_avg": sum(rhs) / len(rhs),
            "rh_min": min(rhs),
            "rh_max": max(rhs),
            "lux_peak": peak_lux,
            "lux_peak_time": peak_lux_time,
            "wind_avg": sum(winds) / len(winds),
            "wind_max": max(winds),
        },
    }
    return state


def data_quality_flags(state: Dict[str, Any]) -> Dict[str, Any]:
    flags = []
    if not (-20 <= state["temp_c"] <= 60):
        flags.append("temp_out_of_range")
    if not (0 <= state["humidity"] <= 1):
        flags.append("humidity_out_of_range")
    if not (0 <= state["soil_moisture"] <= 1):
        flags.append("soil_moisture_out_of_range")
    if not (0 <= state["co2_ppm"] <= 5000):
        flags.append("co2_out_of_range")
    return {"flags": flags, "is_good": len(flags) == 0}
