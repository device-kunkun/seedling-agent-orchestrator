from typing import Dict, Any


def _fix_rh(v: float) -> float:
    """Normalize RH; convert 48/49 style to 0.48/0.49 and clamp to [0, 1]."""
    if v > 1.5:
        v = v / 100.0
    return max(0.0, min(1.0, float(v)))


def get_seedling_demo_data() -> Dict[str, Any]:
    static = {
        "coverage": 0.98,
        "height_cm": 2.7,
        "leaf_age": 1.5,
        "photosynthesis_rate_umol_co2_m2_s": 18.0,
        "soil_temp_c": 20.0,
        "soil_moisture": 0.75,
        "dli_mol_m2_d": 20.0,
        "co2_ppm": 550.0,
    }

    series = {
        "06:00": {"temp_c": 8.5, "rh": _fix_rh(0.68), "lux": 1200, "wind_m_s": 0.05},
        "07:00": {"temp_c": 9.8, "rh": _fix_rh(0.66), "lux": 1500, "wind_m_s": 0.02},
        "08:00": {"temp_c": 11.5, "rh": _fix_rh(0.62), "lux": 1960, "wind_m_s": 0.03},
        "09:00": {"temp_c": 13.5, "rh": _fix_rh(0.58), "lux": 3850, "wind_m_s": 0.05},
        "10:00": {"temp_c": 15.2, "rh": _fix_rh(0.55), "lux": 8460, "wind_m_s": 0.2},
        "11:00": {"temp_c": 17.5, "rh": _fix_rh(0.55), "lux": 13945, "wind_m_s": 0.3},
        "12:00": {"temp_c": 19.6, "rh": _fix_rh(0.53), "lux": 19856, "wind_m_s": 0.3},
        "13:00": {"temp_c": 21.2, "rh": _fix_rh(0.51), "lux": 24310, "wind_m_s": 0.6},
        "14:00": {"temp_c": 22.5, "rh": _fix_rh(48), "lux": 22535, "wind_m_s": 0.4},
        "15:00": {"temp_c": 21.3, "rh": _fix_rh(0.45), "lux": 13940, "wind_m_s": 0.05},
        "16:00": {"temp_c": 18.5, "rh": _fix_rh(0.46), "lux": 8675, "wind_m_s": 0.03},
        "17:00": {"temp_c": 15.8, "rh": _fix_rh(49), "lux": 4323, "wind_m_s": 0.03},
        "18:00": {"temp_c": 14.3, "rh": _fix_rh(0.52), "lux": 543, "wind_m_s": 0.02},
        "19:00": {"temp_c": 12.6, "rh": _fix_rh(0.51), "lux": 57, "wind_m_s": 0.01},
        "20:00": {"temp_c": 10.5, "rh": _fix_rh(0.56), "lux": 0, "wind_m_s": 0.01},
    }
    return {"static": static, "series": series}


def get_sensor_payload(scenario: str) -> Dict[str, Any]:
    """MVP: single scenario; future: swap with real ingestion."""
    if scenario == "seedling_demo":
        return get_seedling_demo_data()
    return get_seedling_demo_data()
