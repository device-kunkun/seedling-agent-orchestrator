from __future__ import annotations

from typing import Dict, Any
import json
import os
import time


def _empty_control_fields() -> Dict[str, int]:
    """
    Receiver-facing flat control schema.
    0 means OFF / no action, 1 means ON / trigger action.
    """
    return {
        "SUPL": 0,       # 补光
        "IRR": 0,        # 浇水（按当前约定触发一次 500ml/盘）
        "TOPR1_ON": 0,   # 东-顶部卷帘开
        "TOPR1_OFF": 0,  # 东-顶部卷帘关
        "TOPR2_ON": 0,   # 西-顶部卷帘开
        "TOPR2_OFF": 0,  # 西-顶部卷帘关
        "SHOR1_ON": 0,   # 东-肩部卷帘开
        "SHOR1_OFF": 0,  # 东-肩部卷帘关
        "SHOR2_ON": 0,   # 西-肩部卷帘开
        "SHOR2_OFF": 0,  # 西-肩部卷帘关
        "Heat_ON": 0,    # 加热开
        "Heat_OFF": 0,   # 加热关
        "FANV": 0,       # 通风
    }


def _build_command_payload(unit_id: str, method_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert workflow action into a stable control command payload.
    """
    ctrl_key_map = {
        "WATER_PULSE": "IRR",
        "WATER_DEEP": "IRR",
        "VENTILATE_ON": "FANV",
        "LIGHT_SUPPLEMENT_ON": "SUPL",
        "HEAT_ON": "Heat_ON",
        "HEAT_OFF": "Heat_OFF",
        "TOPR1_ON": "TOPR1_ON",
        "TOPR1_OFF": "TOPR1_OFF",
        "TOPR2_ON": "TOPR2_ON",
        "TOPR2_OFF": "TOPR2_OFF",
        "SHOR1_ON": "SHOR1_ON",
        "SHOR1_OFF": "SHOR1_OFF",
        "SHOR2_ON": "SHOR2_ON",
        "SHOR2_OFF": "SHOR2_OFF",
    }
    ctrl_key = ctrl_key_map.get(method_name)

    # Keep a flat receiver-facing schema while preserving metadata for debugging.
    control: Dict[str, Any] = _empty_control_fields()

    if method_name in {"WATER_PULSE", "WATER_DEEP"}:
        control["IRR"] = 1
    elif method_name == "VENTILATE_ON":
        control["FANV"] = 1
    elif method_name == "LIGHT_SUPPLEMENT_ON":
        control["SUPL"] = 1
    elif method_name == "HEAT_ON":
        control["Heat_ON"] = 1
    elif method_name == "HEAT_OFF":
        control["Heat_OFF"] = 1
    elif method_name in control:
        control[method_name] = 1

    irrigation_volume_ml_per_tray = 500 if method_name in {"WATER_PULSE", "WATER_DEEP"} else 0

    return {
        "unit_id": unit_id,
        "ctrl_key": ctrl_key,
        "method_name": method_name,
        **control,
        "control": control,
        "irrigation_volume_ml_per_tray": irrigation_volume_ml_per_tray,
        "args": args or {},
        "ts": time.time(),
        "source": "seedling-smart-workflow",
    }


def _mqtt_publish(topic: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Publish one MQTT message using env-based config.
    Required envs for non-sim mode:
      MQTT_PUB_HOST, MQTT_PUB_PORT
    Optional:
      MQTT_PUB_USERNAME, MQTT_PUB_PASSWORD, MQTT_PUB_QOS
    """
    try:
        import paho.mqtt.client as mqtt  # type: ignore
    except Exception as e:  # pragma: no cover
        return {"ok": False, "error": f"paho-mqtt import failed: {e}"}

    host = os.environ.get("MQTT_PUB_HOST", "127.0.0.1")
    port = int(os.environ.get("MQTT_PUB_PORT", "1883"))
    username = os.environ.get("MQTT_PUB_USERNAME")
    password = os.environ.get("MQTT_PUB_PASSWORD")
    qos = int(os.environ.get("MQTT_PUB_QOS", "0"))

    client = mqtt.Client(client_id=f"seedling-executor-{int(time.time()*1000)}", protocol=mqtt.MQTTv311)
    if username:
        client.username_pw_set(username, password)

    try:
        client.connect(host, port, keepalive=30)
        info = client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=qos)
        client.loop(timeout=0.5)
        client.disconnect()
        return {"ok": info.rc == 0, "rc": int(info.rc), "mid": int(info.mid), "host": host, "port": port, "topic": topic}
    except Exception as e:
        return {"ok": False, "error": str(e), "host": host, "port": port, "topic": topic}


def execute_method(
    unit_id: str,
    method_name: str,
    args: Dict[str, Any],
    *,
    emit_logs: bool = True,
) -> Dict[str, Any]:
    """
    Control command execution:
    - Default: simulated execution (backward compatible)
    - When EXECUTOR_MODE=mqtt: publish MQTT control command
    """
    mode = os.environ.get("EXECUTOR_MODE", "simulate").strip().lower()
    payload = _build_command_payload(unit_id, method_name, args)

    if mode != "mqtt":
        if emit_logs:
            print(f"[EXECUTE-SIM] unit={unit_id} method={method_name} args={args}")
        return {"ok": True, "message": "executed (simulated)", "mode": "simulated", "command_payload": payload}

    device_code = os.environ.get("MQTT_DEVICE_CODE", unit_id)
    base_topic = os.environ.get("MQTT_CMD_TOPIC", "seedling/{device_code}/commands")
    topic = base_topic.format(unit_id=unit_id, method_name=method_name, device_code=device_code)
    pub = _mqtt_publish(topic, payload)

    if pub.get("ok"):
        if emit_logs:
            print(f"[EXECUTE-MQTT] unit={unit_id} method={method_name} topic={topic} args={args}")
        return {"ok": True, "message": "executed via mqtt", "mode": "mqtt", "topic": topic, "publish": pub}

    # Fall back to simulated path to keep workflow resilient
    if emit_logs:
        print(f"[EXECUTE-MQTT-FAILED] unit={unit_id} method={method_name} topic={topic} error={pub}")
    return {
        "ok": False,
        "message": "mqtt publish failed",
        "mode": "mqtt",
        "topic": topic,
        "publish": pub,
        "fallback": {"ok": True, "message": "executed (simulated fallback)"},
        "command_payload": payload,
    }
