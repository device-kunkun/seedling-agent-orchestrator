"""Dependency-light, deterministic walkthrough of the Agent control loop."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
from typing import Any, Dict, Iterator

from .decision_engine import decide_with_gpt
from .executor import execute_method
from .feature_engineering import build_state_from_payload, data_quality_flags
from .method_registry import load_methods, methods_to_allowed_cards
from .models_local.model_b_mechanistic import predict_mechanistic
from .rule_kb import build_rule_context, load_rule_kb
from .sensor_provider import get_sensor_payload
from .validators import check_constraints, clamp_args
from .vision_mock_cases import get_mock_case


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def _forced_offline_modes() -> Iterator[None]:
    """Guarantee the demo never calls an LLM endpoint or MQTT broker."""
    previous = {
        "DECISION_MODE": os.environ.get("DECISION_MODE"),
        "EXECUTOR_MODE": os.environ.get("EXECUTOR_MODE"),
    }
    os.environ["DECISION_MODE"] = "mock"
    os.environ["EXECUTOR_MODE"] = "simulate"
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def run_offline_workflow(
    *,
    vision_case: str = "first_leaf_normal",
    scenario: str = "seedling_demo",
    unit_id: str = "offline-demo",
    at: str = "14:00",
) -> Dict[str, Any]:
    """Run Sense -> Perceive -> Reason -> Validate -> Act -> Observe offline."""
    payload = get_sensor_payload(scenario)
    state = build_state_from_payload(payload, current_time=at)
    quality = data_quality_flags(state)

    vision = get_mock_case(vision_case)
    mechanistic = predict_mechanistic(state)
    state_with_model = {**state, "photosynthesis_A": mechanistic["photosynthesis_A"]}
    predictions = {
        "model_vision": vision,
        "model_mechanistic": mechanistic,
    }

    methods_path = PROJECT_ROOT / "configs" / "methods.yaml"
    rules_path = PROJECT_ROOT / "configs" / "rule_kb.json"
    method_defs = load_methods(str(methods_path))
    allowed_methods = methods_to_allowed_cards(method_defs)
    rule_context = build_rule_context(
        state_with_model,
        predictions,
        kb=load_rule_kb(str(rules_path)),
    )

    with _forced_offline_modes():
        decision = decide_with_gpt(
            model="offline-mock",
            state=state_with_model,
            predictions=predictions,
            allowed_methods=allowed_methods,
            quality=quality,
            rule_context=rule_context,
            recent_actions=[],
        )

        method_def = next(
            (item for item in method_defs if item["method_name"] == decision["method_name"]),
            None,
        )
        if method_def is None:
            raise RuntimeError(f"decision returned an unknown method: {decision['method_name']}")

        args, arg_warnings = clamp_args(
            decision.get("args", {}),
            method_def.get("args_schema", {}),
        )
        valid, validation_message = check_constraints(
            unit_id,
            decision["method_name"],
            method_def,
            state_with_model,
        )

        final_method = decision["method_name"]
        degraded_to = None
        if not valid or float(decision.get("confidence", 0.0)) < 0.5:
            degraded_to = "ALERT_CHECK_SENSOR" if not quality["is_good"] else "NO_OP_WAIT"
            final_method = degraded_to
            args = {}

        execution = execute_method(
            unit_id,
            final_method,
            args,
            emit_logs=False,
        )

    vision_features = vision.get("vision_features", {})
    trace = [
        {
            "step": "sense",
            "status": "ok",
            "state": {
                "at": state_with_model["current_time"],
                "temp_c": state_with_model["temp_c"],
                "humidity": state_with_model["humidity"],
                "soil_moisture": state_with_model["soil_moisture"],
                "par_umol": state_with_model["par_umol"],
            },
            "quality": quality,
        },
        {
            "step": "perceive",
            "status": "ok" if vision.get("vision_enabled") else "degraded",
            "vision": {
                "case_id": vision.get("case_id"),
                "label": vision.get("case_label"),
                "kind": vision.get("case_kind"),
                "enabled": vision.get("vision_enabled"),
                "stage": vision_features.get("key_period_name"),
                "anomaly_notes": vision_features.get("anomaly_notes", []),
            },
            "mechanistic": mechanistic,
        },
        {
            "step": "reason",
            "status": "ok",
            "inferred_stage": rule_context["inferred_stage"]["stage"],
            "rule_categories": sorted(rule_context["rule_summary"]),
            "decision": decision,
        },
        {
            "step": "validate",
            "status": "ok" if valid else "blocked",
            "message": validation_message,
            "arg_warnings": arg_warnings,
            "degraded_to": degraded_to,
        },
        {
            "step": "act",
            "status": "simulated",
            "method": final_method,
            "result": execution,
        },
        {
            "step": "observe",
            "status": "ok" if execution.get("ok") else "failed",
            "summary": execution.get("message"),
        },
    ]

    return {
        "mode": {"decision": "mock", "execution": "simulate", "network": False},
        "input": {
            "scenario": scenario,
            "unit_id": unit_id,
            "at": at,
            "vision_case": vision_case,
        },
        "trace": trace,
        "decision": decision,
        "final_method": final_method,
        "execution": execution,
    }
