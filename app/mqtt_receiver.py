from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Callable, List
import json
import os
import threading
import time
import ssl
import re
import math

from .mqtt_store import put_latest, put_raw


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class MqttConfig:
    host: str = os.environ.get("MQTT_HOST", "127.0.0.1")
    port: int = int(os.environ.get("MQTT_PORT", "1883"))
    topic: str = os.environ.get("MQTT_TOPIC", "seedling/+/telemetry")
    username: Optional[str] = os.environ.get("MQTT_USERNAME")
    password: Optional[str] = os.environ.get("MQTT_PASSWORD")
    client_id: str = os.environ.get("MQTT_CLIENT_ID", "seedling-agent-subscriber")
    qos: int = int(os.environ.get("MQTT_QOS", "0"))
    keepalive: int = int(os.environ.get("MQTT_KEEPALIVE", "60"))
    tls_enabled: bool = _env_bool("MQTT_TLS_ENABLED")
    tls_insecure: bool = _env_bool("MQTT_TLS_INSECURE")
    reconnect_delay_sec: int = int(os.environ.get("MQTT_RECONNECT_DELAY_SEC", "5"))
    max_reconnect_attempts: int = int(os.environ.get("MQTT_MAX_RECONNECT_ATTEMPTS", "10"))

class MqttManager:
    """
    MQTT subscriber that writes latest payloads into in-memory store.
    Message format (JSON) supported:
      A) {"unit_id":"U-001","scenario":"seedling_demo","payload":{...}}
      B) {"unit_id":"U-001","scenario":"seedling_demo","static":{...},"series":{...}}
    """

    def __init__(self, cfg: MqttConfig):
        self.cfg = cfg
        self._client = None
        self._lock = threading.Lock()
        self._running = False
        self._last_error: Optional[str] = None
        self._connected_at_ts: Optional[float] = None
        self._reconnect_attempts = 0
        self._handlers: Dict[str, List[Callable[[str, str], None]]] = {}
        self._default_handler: Optional[Callable[[str, str], None]] = self._handle_payload

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def last_error(self) -> Optional[str]:
        with self._lock:
            return self._last_error

    @property
    def connected_at_ts(self) -> Optional[float]:
        with self._lock:
            return self._connected_at_ts

    def status(self) -> Dict[str, Any]:
        return {
            "running": self.running,
            "last_error": self.last_error,
            "connected_at_ts": self.connected_at_ts,
            "cfg": {
                "host": self.cfg.host,
                "port": self.cfg.port,
                "topic": self.cfg.topic,
                "client_id": self.cfg.client_id,
                "qos": self.cfg.qos,
                "tls_enabled": self.cfg.tls_enabled,
                "tls_insecure": self.cfg.tls_insecure,
            },
        }

    def add_handler(self, topic: str, handler: Callable[[str, str], None]) -> None:
        self._handlers.setdefault(topic, []).append(handler)

    def set_default_handler(self, handler: Callable[[str, str], None]) -> None:
        self._default_handler = handler

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._last_error = None

        try:
            import paho.mqtt.client as mqtt  # type: ignore
        except Exception as e:  # pragma: no cover
            with self._lock:
                self._last_error = f"paho-mqtt import failed: {e}"
            raise

        client = mqtt.Client(client_id=self.cfg.client_id, protocol=mqtt.MQTTv311)
        if self.cfg.username:
            client.username_pw_set(self.cfg.username, self.cfg.password)

        if self.cfg.tls_enabled:
            client.tls_set(
                ca_certs=None,
                certfile=None,
                keyfile=None,
                cert_reqs=ssl.CERT_REQUIRED,
                tls_version=ssl.PROTOCOL_TLS,
            )
            client.tls_insecure_set(self.cfg.tls_insecure)

        client.on_connect = self._on_connect
        client.on_message = self._on_message
        client.on_disconnect = self._on_disconnect

        try:
            client.connect(self.cfg.host, self.cfg.port, keepalive=self.cfg.keepalive)
            client.loop_start()
        except Exception as e:
            with self._lock:
                self._last_error = f"connect failed: {e}"
            raise

        with self._lock:
            self._client = client
            self._running = True

    def stop(self) -> None:
        with self._lock:
            client = self._client
            self._client = None
            self._running = False
            self._connected_at_ts = None
        if client is not None:
            try:
                client.loop_stop()
            except Exception:
                pass
            try:
                client.disconnect()
            except Exception:
                pass

    # ---- callbacks ----
    def _on_connect(self, client, userdata, flags, rc):
        # rc == 0 success
        if rc == 0:
            with self._lock:
                self._connected_at_ts = time.time()
                self._last_error = None
                self._reconnect_attempts = 0
            try:
                client.subscribe(self.cfg.topic, qos=self.cfg.qos)
            except Exception as e:
                with self._lock:
                    self._last_error = f"subscribe failed: {e}"
        else:
            with self._lock:
                self._last_error = f"connect failed rc={rc}"

    def _on_disconnect(self, client, userdata, rc):
        with self._lock:
            self._connected_at_ts = None
        if rc != 0 and self.running:
            with self._lock:
                self._last_error = f"unexpected disconnect rc={rc}"
            self._try_reconnect()

    def _try_reconnect(self):
        with self._lock:
            if self._reconnect_attempts >= self.cfg.max_reconnect_attempts:
                self._last_error = f"max reconnect attempts reached: {self.cfg.max_reconnect_attempts}"
                return
            self._reconnect_attempts += 1
            attempt = self._reconnect_attempts
            delay = max(1, int(self.cfg.reconnect_delay_sec))
            client = self._client
        time.sleep(delay)
        if client is None:
            return
        try:
            client.reconnect()
        except Exception as e:
            with self._lock:
                self._last_error = f"reconnect attempt {attempt} failed: {e}"

    def _on_message(self, client, userdata, msg):
        try:
            topic = str(getattr(msg, "topic", ""))
            raw = msg.payload.decode("utf-8", errors="replace")
            received_at_ts = time.time()
            put_raw(topic=topic, raw=raw, parsed_ok=False, note="received")

            matched = False
            for pattern, handlers in self._handlers.items():
                if self._topic_matches(pattern, topic):
                    matched = True
                    for h in handlers:
                        h(topic, raw)

            if not matched and self._default_handler is not None:
                self._default_handler(topic, raw, received_at_ts)
                put_raw(topic=topic, raw=raw, parsed_ok=True, note="handled_by_default")
        except Exception as e:
            with self._lock:
                self._last_error = f"on_message failed: {e}"
            try:
                put_raw(topic=str(getattr(msg, "topic", "")), raw=msg.payload.decode("utf-8", errors="replace"), parsed_ok=False, note=f"on_message_error:{e}")
            except Exception:
                pass

    @staticmethod
    def _topic_matches(pattern: str, topic: str) -> bool:
        """
        Minimal MQTT wildcard match for + and #.
        """
        p = pattern.split("/")
        t = topic.split("/")
        i = 0
        while i < len(p):
            if p[i] == "#":
                return True
            if i >= len(t):
                return False
            if p[i] != "+" and p[i] != t[i]:
                return False
            i += 1
        return i == len(t)

    @staticmethod
    def _format_time_key(ts: float) -> str:
        return time.strftime("%H:%M", time.localtime(ts))

    def _handle_payload(self, topic: str, raw: str, received_at_ts: Optional[float] = None) -> None:
        data = json.loads(raw)
        if not isinstance(data, dict):
            return

        unit_id = str(data.get("unit_id") or data.get("unit") or "")
        if not unit_id:
            # New convention: testagent/sensor/{device_code}
            # Fallback to topic suffix when payload does not carry unit_id.
            parts = topic.split("/")
            if len(parts) >= 3:
                unit_id = parts[-1]
        scenario = str(data.get("scenario") or "seedling_demo")
        if not unit_id:
            return

        ts_for_key = received_at_ts
        if ts_for_key is None:
            for k in ("timestamp", "ts", "time"):
                try:
                    if k in data and data[k] is not None:
                        ts_for_key = float(data[k])
                        break
                except Exception:
                    continue
        if ts_for_key is None:
            ts_for_key = time.time()
        time_key = self._format_time_key(ts_for_key)

        payload = data.get("payload")
        parse_meta: Dict[str, Any] = {}
        if not isinstance(payload, dict):
            static = data.get("static")
            series = data.get("series")
            if isinstance(static, dict) and isinstance(series, dict):
                payload = {"static": static, "series": series}

        # New format support: flat sensor/status json with standard keys
        # e.g. AIRT/AIRH/LIGHT/WIND/CO2/SOIT/SOIH ...
        if not isinstance(payload, dict):
            payload, parse_meta = self._convert_flat_iot_message_to_payload(data, time_key=time_key)

        if not isinstance(payload, dict):
            return

        put_latest(
            unit_id=unit_id,
            scenario=scenario,
            payload=payload,
            meta={"topic": topic, "qos": self.cfg.qos, **parse_meta},
        )

    @staticmethod
    def _pick_grouped_value(data: Dict[str, Any], base_key: str) -> Optional[float]:
        """
        Support both base key (AIRT) and grouped key (AIRT1/AIRT2...).
        Picks base key first; otherwise averages non-zero grouped values.
        """
        if base_key in data:
            try:
                return float(data[base_key])
            except Exception:
                return None
        pattern = re.compile(rf"^{re.escape(base_key)}(\d+)$")
        candidates = []
        for k, v in data.items():
            m = pattern.match(k)
            if not m:
                continue
            try:
                idx = int(m.group(1))
                fv = float(v)
                candidates.append((idx, fv))
            except Exception:
                continue
        if not candidates:
            return None
        candidates.sort(key=lambda x: x[0])
        non_zero = [v for _, v in candidates if abs(v) > 1e-9]
        values = non_zero if non_zero else [v for _, v in candidates]
        return float(sum(values) / len(values))

    @staticmethod
    def _scale_temperature(v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        x = float(v)
        if abs(x) >= 100:
            return x / 10.0
        return x

    @staticmethod
    def _scale_humidity_ratio(v: Optional[float]) -> Optional[float]:
        """
        Internal workflow expects RH in [0,1].
        Common device encodings:
        - 560 => 56.0% => 0.56
        - 160 => 16.0% => 0.16
        - 56  => 56%   => 0.56
        - 0.56 => already normalized
        """
        if v is None:
            return None
        x = float(v)
        if x < 0:
            return None
        if x <= 1.0:
            return x
        if x >= 100:
            return x / 1000.0
        return x / 100.0

    @staticmethod
    def _scale_humidity_pct(v: Optional[float]) -> Optional[float]:
        """
        For keys that represent humidity-like values but are stored internally as [0,1]
        later (soil moisture shares the same normalization in current workflow).
        """
        return MqttManager._scale_humidity_ratio(v)

    @staticmethod
    def _scale_light_lux(v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        x = float(v)
        if x < 0:
            return None
        # Keep raw lux by default. If future devices encode x10, tune here.
        return x

    @staticmethod
    def _scale_co2_ppm(v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        x = float(v)
        if x < 0:
            return None
        return x

    @staticmethod
    def _scale_wind(v: Optional[float]) -> Optional[float]:
        if v is None:
            return None
        x = float(v)
        if abs(x) >= 100:
            return x / 10.0
        if abs(x) >= 10:
            return x / 10.0
        return x

    def _grouped_probe_summary(self, data: Dict[str, Any], base_key: str) -> Dict[str, Any]:
        raw_values: Dict[str, float] = {}
        if base_key in data:
            try:
                raw_values[base_key] = float(data[base_key])
            except Exception:
                pass
        pattern = re.compile(rf"^{re.escape(base_key)}(\d+)$")
        for k, v in data.items():
            if not pattern.match(k):
                continue
            try:
                raw_values[k] = float(v)
            except Exception:
                continue
        ordered = dict(sorted(raw_values.items(), key=lambda kv: kv[0]))
        non_zero = {k: v for k, v in ordered.items() if abs(v) > 1e-9}
        return {
            "raw_values": ordered,
            "non_zero_values": non_zero,
            "aggregation": "mean_non_zero_else_mean_all",
        }

    @staticmethod
    def _rule_desc_temperature(v: Optional[float]) -> str:
        if v is None:
            return "none"
        return "divide_by_10_if_abs_ge_100_else_identity"

    @staticmethod
    def _rule_desc_humidity_ratio(v: Optional[float]) -> str:
        if v is None:
            return "none"
        x = float(v)
        if x <= 1.0:
            return "identity_[0,1]"
        if x >= 100:
            return "divide_by_1000_to_ratio"
        return "divide_by_100_to_ratio"

    @staticmethod
    def _rule_desc_light(v: Optional[float]) -> str:
        return "identity_lux"

    @staticmethod
    def _rule_desc_co2(v: Optional[float]) -> str:
        return "identity_ppm"

    @staticmethod
    def _rule_desc_wind(v: Optional[float]) -> str:
        if v is None:
            return "none"
        x = abs(float(v))
        if x >= 10:
            return "divide_by_10_if_abs_ge_10_else_identity"
        return "identity"

    def _convert_flat_iot_message_to_payload(self, data: Dict[str, Any], time_key: str = "20:00") -> tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
        """
        Convert flat IoT message keys to current internal payload schema:
          payload = {"static": {...}, "series": {"HH:MM": {...}}}
        """
        airt_raw = self._pick_grouped_value(data, "AIRT")
        airh_raw = self._pick_grouped_value(data, "AIRH")
        light_raw = self._pick_grouped_value(data, "LIGHT")
        wind_raw = self._pick_grouped_value(data, "WIND")
        co2_raw = self._pick_grouped_value(data, "CO2")
        soit_raw = self._pick_grouped_value(data, "SOIT")
        soih_raw = self._pick_grouped_value(data, "SOIH")

        airt = self._scale_temperature(airt_raw)
        airh = self._scale_humidity_ratio(airh_raw)
        light = self._scale_light_lux(light_raw)
        wind = self._scale_wind(wind_raw)
        co2 = self._scale_co2_ppm(co2_raw)
        soit = self._scale_temperature(soit_raw)
        soih = self._scale_humidity_pct(soih_raw)

        # If required environmental keys are absent, treat as non-sensor payload.
        if airt is None and airh is None and light is None and wind is None:
            return None, {}

        static = {
            "coverage": float(data.get("coverage", 0.98)),
            "height_cm": float(data.get("height_cm", 2.7)),
            "leaf_age": float(data.get("leaf_age", 1.5)),
            "photosynthesis_rate_umol_co2_m2_s": float(data.get("photosynthesis_rate_umol_co2_m2_s", 18.0)),
            "soil_temp_c": float(soit if soit is not None else 20.0),
            "soil_moisture": float(soih if soih is not None else 0.75),
            "dli_mol_m2_d": float(data.get("dli_mol_m2_d", 20.0)),
            "co2_ppm": float(co2 if co2 is not None else 550.0),
        }
        series = {
            time_key: {
                "temp_c": float(airt if airt is not None else 10.5),
                "rh": float(airh if airh is not None else 0.56),
                "lux": float(light if light is not None else 0.0),
                "wind_m_s": float(wind if wind is not None else 0.01),
            }
        }
        parse_meta = {
            "parse_source": "flat_iot_message",
            "parse_detail": {
                "AIRT": {
                    **self._grouped_probe_summary(data, "AIRT"),
                    "scaled_value": airt,
                    "scale_rule": self._rule_desc_temperature(airt_raw),
                    "mapped_to": f"series.{time_key}.temp_c",
                },
                "AIRH": {
                    **self._grouped_probe_summary(data, "AIRH"),
                    "scaled_value": airh,
                    "scale_rule": self._rule_desc_humidity_ratio(airh_raw),
                    "mapped_to": f"series.{time_key}.rh",
                },
                "LIGHT": {
                    **self._grouped_probe_summary(data, "LIGHT"),
                    "scaled_value": light,
                    "scale_rule": self._rule_desc_light(light_raw),
                    "mapped_to": f"series.{time_key}.lux",
                },
                "WIND": {
                    **self._grouped_probe_summary(data, "WIND"),
                    "scaled_value": wind,
                    "scale_rule": self._rule_desc_wind(wind_raw),
                    "mapped_to": f"series.{time_key}.wind_m_s",
                },
                "CO2": {
                    **self._grouped_probe_summary(data, "CO2"),
                    "scaled_value": co2,
                    "scale_rule": self._rule_desc_co2(co2_raw),
                    "mapped_to": "static.co2_ppm",
                },
                "SOIT": {
                    **self._grouped_probe_summary(data, "SOIT"),
                    "scaled_value": soit,
                    "scale_rule": self._rule_desc_temperature(soit_raw),
                    "mapped_to": "static.soil_temp_c",
                },
                "SOIH": {
                    **self._grouped_probe_summary(data, "SOIH"),
                    "scaled_value": soih,
                    "scale_rule": self._rule_desc_humidity_ratio(soih_raw),
                    "mapped_to": "static.soil_moisture",
                },
            },
        }
        return {"static": static, "series": series}, parse_meta
