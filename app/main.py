from fastapi import FastAPI, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles

from .sensor_provider import get_sensor_payload
from .feature_engineering import build_state_from_payload, data_quality_flags
from .models_local.model_a_vision import predict_vision
from .models_local.model_b_mechanistic import predict_mechanistic
from .method_registry import load_methods, methods_to_allowed_cards
from .decision_engine import decide_with_gpt
from .validators import clamp_args, check_constraints, record_action
from .executor import execute_method
from .storage import append_jsonl
from .image_group_provider import get_default_image_root, list_image_groups, pick_group_files
from .vision_day_cache import get_cached as get_cached_vision, set_cached as set_cached_vision, cache_stats as vision_cache_stats, clear_cache as clear_vision_cache
from .vision_render import render_yolo_group
from .mqtt_store import get_latest as mqtt_get_latest, stats as mqtt_stats, raw_latest as mqtt_raw_latest_store, clear as mqtt_clear_all
from .mqtt_receiver import MqttConfig, MqttManager
from .rule_kb import build_rule_context
from .vision_mock_cases import list_mock_cases, get_mock_case

import os

app = FastAPI(title="Seedling Smart Workflow MVP")

# Serve run artifacts (e.g., rendered images) for local debugging/UI.
app.mount("/runs", StaticFiles(directory="runs", check_dir=False), name="runs")

# MQTT manager (optional; started only if enabled or via API)
app.state.mqtt_manager = MqttManager(MqttConfig())


@app.on_event("shutdown")
def _shutdown():
    try:
        app.state.mqtt_manager.stop()
    except Exception:
        pass

DECISION_LOG = "runs/decisions.jsonl"
EXEC_LOG = "runs/executions.jsonl"
GPT_MODEL = os.environ.get("GPT_MODEL", "gpt-4.1-mini")


@app.get("/sense")
def sense(scenario: str = "seedling_demo", at: str | None = None):
    payload = get_sensor_payload(scenario)
    state = build_state_from_payload(payload, current_time=at)
    quality = data_quality_flags(state)
    return {"payload": payload, "state": state, "quality": quality}


@app.get("/vision_groups")
def vision_groups():
    root = get_default_image_root()
    groups = list_image_groups(root)
    return {"root": str(root), "groups": groups}


@app.get("/vision_cache")
def vision_cache():
    return vision_cache_stats()


@app.post("/vision_cache_clear")
def vision_cache_clear():
    clear_vision_cache()
    return {"ok": True}


@app.get("/vision_preview")
def vision_preview(date: str = "2025-04-11", limit: int = 20, use_cache: bool = True):
    """
    Debug endpoint: run YOLO on one day's image group and return the raw vision output.
    """
    cached = get_cached_vision(date, limit) if use_cache else None
    if cached is not None:
        return {"cached": True, "date": date, "limit": limit, "vision": cached}

    root = get_default_image_root()
    image_paths = pick_group_files(root, date=date, limit=limit)
    if not image_paths:
        return {"error": "no_images_found", "root": str(root), "date": date, "limit": limit}

    # state is not used by vision inference currently, but keep signature stable
    vision = predict_vision({}, image_paths=image_paths)
    if bool(vision.get("vision_enabled")):
        set_cached_vision(date, limit, vision)
    return {"cached": False, "date": date, "limit": limit, "vision": vision}


@app.get("/vision_mock_cases")
def vision_mock_cases():
    return {"cases": list_mock_cases()}


@app.get("/vision_mock_preview")
def vision_mock_preview(case_id: str = "first_leaf_normal"):
    try:
        vision = get_mock_case(case_id)
    except KeyError:
        return {"error": "mock_case_not_found", "case_id": case_id, "available_cases": list_mock_cases()}
    return {"mock": True, "case_id": case_id, "vision": vision}


@app.get("/vision_preview_render")
def vision_preview_render(date: str = "2025-04-11", limit: int = 20, conf: float | None = None):
    """
    Render YOLO detections onto images of a given day and write outputs to runs/vision_renders/.
    Returns a manifest with URLs under /runs/... for frontend display.
    """
    from .models_local.model_a_vision import _lazy_load_ultralytics_model, _get_model_path  # local import to avoid import-time deps
    from pathlib import Path

    root = get_default_image_root()
    image_paths = pick_group_files(root, date=date, limit=limit)
    if not image_paths:
        return {"error": "no_images_found", "root": str(root), "date": date, "limit": limit}

    model_path = _get_model_path()
    model = _lazy_load_ultralytics_model(model_path)

    manifest = render_yolo_group(model=model, image_paths=image_paths, out_root=Path("runs"), date=date, conf=conf)
    manifest["vision_model_path"] = model_path
    return manifest


@app.get("/mqtt/status")
def mqtt_status():
    return {"mqtt": app.state.mqtt_manager.status(), "store": mqtt_stats()}


@app.post("/mqtt/start")
def mqtt_start():
    """Start the MQTT subscriber using environment-only configuration."""
    mgr: MqttManager = app.state.mqtt_manager
    mgr.cfg = MqttConfig()
    try:
        mgr.start()
        return {"ok": True, "mqtt": mgr.status()}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "mqtt": mgr.status()}

@app.post("/mqtt/stop")
def mqtt_stop():
    mgr: MqttManager = app.state.mqtt_manager
    mgr.stop()
    return {"ok": True, "mqtt": mgr.status()}


@app.get("/mqtt/latest")
def mqtt_latest(unit_id: str, scenario: str = "seedling_demo"):
    obj = mqtt_get_latest(unit_id=unit_id, scenario=scenario)
    if obj is None:
        return {"found": False, "unit_id": unit_id, "scenario": scenario}
    return {"found": True, **obj}


@app.get("/mqtt/parsed_latest")
def mqtt_parsed_latest(unit_id: str, scenario: str = "seedling_demo"):
    obj = mqtt_get_latest(unit_id=unit_id, scenario=scenario)
    if obj is None:
        return {"found": False, "unit_id": unit_id, "scenario": scenario}
    meta = obj.get("meta") or {}
    return {
        "found": True,
        "unit_id": unit_id,
        "scenario": scenario,
        "received_at_ts": obj.get("received_at_ts"),
        "topic": meta.get("topic"),
        "parse_source": meta.get("parse_source"),
        "parse_detail": meta.get("parse_detail", {}),
        "payload": obj.get("payload"),
    }


@app.get("/mqtt/raw_latest")
def mqtt_raw_latest(limit: int = 20):
    return mqtt_raw_latest_store(limit=limit)


@app.post("/mqtt/clear")
def mqtt_clear():
    mqtt_clear_all()
    return {"ok": True}


@app.get("/sense_mqtt")
def sense_mqtt(unit_id: str, scenario: str = "seedling_demo", at: str | None = None):
    obj = mqtt_get_latest(unit_id=unit_id, scenario=scenario)
    if obj is None:
        return {"error": "no_mqtt_payload", "unit_id": unit_id, "scenario": scenario}
    payload = obj["payload"]
    state = build_state_from_payload(payload, current_time=at)
    quality = data_quality_flags(state)
    return {"mqtt": {"received_at_ts": obj.get("received_at_ts"), "meta": obj.get("meta")}, "payload": payload, "state": state, "quality": quality}


@app.post("/run_mqtt")
def run_mqtt(
    unit_id: str,
    scenario: str = "seedling_demo",
    at: str | None = None,
    vision_date: str = "2025-04-11",
    vision_limit: int = 20,
    vision_use_cache: bool = True,
    vision_mock_case: str | None = None,
):
    """
    Run the full workflow using the latest MQTT payload for (unit_id, scenario).
    Keeps the demo /run endpoint intact.
    """
    obj = mqtt_get_latest(unit_id=unit_id, scenario=scenario)
    if obj is None:
        return {"error": "no_mqtt_payload", "unit_id": unit_id, "scenario": scenario}

    payload = obj["payload"]
    state = build_state_from_payload(payload, current_time=at)
    quality = data_quality_flags(state)

    # Vision (day-level cache) + mechanistic model
    if vision_mock_case:
        try:
            pred_vision = get_mock_case(vision_mock_case)
        except KeyError:
            return {"error": "mock_case_not_found", "case_id": vision_mock_case, "available_cases": list_mock_cases()}
        vision_meta = {"source": "mock_case", "case_id": vision_mock_case}
    else:
        cached_vision = get_cached_vision(vision_date, vision_limit) if vision_use_cache else None
        if isinstance(cached_vision, dict) and cached_vision.get("vision_enabled") and "vision_features" not in cached_vision:
            cached_vision = None
        if cached_vision is not None:
            pred_vision = cached_vision
            vision_meta = {"source": "cache", "date": vision_date, "limit": vision_limit}
        else:
            root = get_default_image_root()
            image_paths = pick_group_files(root, date=vision_date, limit=vision_limit)
            if image_paths:
                pred_vision = predict_vision(state, image_paths=image_paths)
                if bool(pred_vision.get("vision_enabled")):
                    set_cached_vision(vision_date, vision_limit, pred_vision)
                vision_meta = {"source": "image_group", "root": str(root), "date": vision_date, "limit": vision_limit}
            else:
                pred_vision = {
                    "vision_enabled": False,
                    "vision_note": "no images found for vision_date",
                    "vision_date": vision_date,
                }
                vision_meta = {"source": "none", "root": str(get_default_image_root()), "date": vision_date, "limit": vision_limit}

    pred_mech = predict_mechanistic(state)
    state_with_A = dict(state)
    state_with_A["photosynthesis_A"] = pred_mech["photosynthesis_A"]
    predictions = {"model_vision": pred_vision, "model_mechanistic": pred_mech}

    method_defs = load_methods()
    allowed = methods_to_allowed_cards(method_defs)

    rule_context = build_rule_context(state_with_A, predictions)
    decision = decide_with_gpt(
        model=GPT_MODEL,
        state=state_with_A,
        predictions=predictions,
        allowed_methods=allowed,
        quality=quality,
        rule_context=rule_context,
        recent_actions=[],
    )

    append_jsonl(
        DECISION_LOG,
        {
            "unit_id": unit_id,
            "scenario": scenario,
            "at": at,
            "vision_meta": vision_meta,
            "mqtt": {"received_at_ts": obj.get("received_at_ts"), "meta": obj.get("meta")},
            "state": state_with_A,
            "predictions": predictions,
            "rule_context": rule_context,
            "allowed_methods": allowed,
            "quality": quality,
            "decision": decision,
        },
    )

    mdef = next((m for m in method_defs if m["method_name"] == decision["method_name"]), None)
    if mdef is None:
        decision = {"method_name": "ALERT_CHECK_SENSOR", "reason": "method not found", "args": {}, "confidence": 0.0}
        mdef = next(m for m in method_defs if m["method_name"] == "ALERT_CHECK_SENSOR")

    args, arg_warnings = clamp_args(decision.get("args", {}), mdef.get("args_schema", {}))
    ok, msg = check_constraints(unit_id, decision["method_name"], mdef, state_with_A)
    final_method = decision["method_name"]
    degraded_to = None

    if (not ok) or (decision.get("confidence", 0) < 0.5):
        degraded_to = "ALERT_CHECK_SENSOR" if not quality["is_good"] else "NO_OP_WAIT"
        final_method = degraded_to
        args = {}
        msg = f"degraded: ok={ok}, confidence={decision.get('confidence')}, quality={quality}"

    exec_res = execute_method(unit_id, final_method, args)
    record_action(unit_id, final_method, extra={"reason": decision.get("reason", ""), "degraded_to": degraded_to})

    append_jsonl(
        EXEC_LOG,
        {
            "unit_id": unit_id,
            "scenario": scenario,
            "at": at,
            "vision_meta": vision_meta,
            "mqtt": {"received_at_ts": obj.get("received_at_ts"), "meta": obj.get("meta")},
            "decision": decision,
            "validated": ok,
            "validate_msg": msg,
            "arg_warnings": arg_warnings,
            "final_method": final_method,
            "degraded_to": degraded_to,
            "exec_res": exec_res,
        },
    )

    return {
        "state": state_with_A,
        "predictions": predictions,
        "quality": quality,
        "decision": decision,
        "validated": ok,
        "validate_msg": msg,
        "arg_warnings": arg_warnings,
        "final_method": final_method,
        "degraded_to": degraded_to,
        "exec_res": exec_res,
        "vision_meta": vision_meta,
        "mqtt": {"received_at_ts": obj.get("received_at_ts"), "meta": obj.get("meta")},
    }


@app.post("/run")
def run(
    scenario: str = "seedling_demo",
    unit_id: str = "demo-unit",
    at: str | None = None,
    vision_date: str = "2025-04-11",
    vision_limit: int = 20,
    vision_use_cache: bool = True,
    vision_mock_case: str | None = None,
):
    payload = get_sensor_payload(scenario)
    state = build_state_from_payload(payload, current_time=at)
    quality = data_quality_flags(state)

    # 本地模型
    # Vision is computed once per day and reused for all sensor reports in that day.
    if vision_mock_case:
        try:
            pred_vision = get_mock_case(vision_mock_case)
        except KeyError:
            return {"error": "mock_case_not_found", "case_id": vision_mock_case, "available_cases": list_mock_cases()}
        vision_meta = {"source": "mock_case", "case_id": vision_mock_case}
    else:
        cached_vision = get_cached_vision(vision_date, vision_limit) if vision_use_cache else None
        # If cache was created before vision_features existed, force recompute.
        if isinstance(cached_vision, dict) and cached_vision.get("vision_enabled") and "vision_features" not in cached_vision:
            cached_vision = None
        if cached_vision is not None:
            pred_vision = cached_vision
            vision_meta = {"source": "cache", "date": vision_date, "limit": vision_limit}
        else:
            root = get_default_image_root()
            image_paths = pick_group_files(root, date=vision_date, limit=vision_limit)
            if image_paths:
                pred_vision = predict_vision(state, image_paths=image_paths)
                if bool(pred_vision.get("vision_enabled")):
                    set_cached_vision(vision_date, vision_limit, pred_vision)
                vision_meta = {"source": "image_group", "root": str(root), "date": vision_date, "limit": vision_limit}
            else:
                pred_vision = {"vision_enabled": False, "vision_note": "no images found for vision_date", "vision_date": vision_date}
                vision_meta = {"source": "none", "root": str(get_default_image_root()), "date": vision_date, "limit": vision_limit}

    pred_mech = predict_mechanistic(state)
    state_with_A = dict(state)
    state_with_A["photosynthesis_A"] = pred_mech["photosynthesis_A"]

    predictions = {"model_vision": pred_vision, "model_mechanistic": pred_mech}

    # 方法白名单
    method_defs = load_methods()
    allowed = methods_to_allowed_cards(method_defs)

    # GPT 决策
    rule_context = build_rule_context(state_with_A, predictions)
    decision = decide_with_gpt(
        model=GPT_MODEL,
        state=state_with_A,
        predictions=predictions,
        allowed_methods=allowed,
        quality=quality,
        rule_context=rule_context,
        recent_actions=[],
    )

    append_jsonl(
        DECISION_LOG,
        {
            "unit_id": unit_id,
            "scenario": scenario,
            "at": at,
            "vision_meta": vision_meta,
            "state": state_with_A,
            "predictions": predictions,
            "rule_context": rule_context,
            "allowed_methods": allowed,
            "quality": quality,
            "decision": decision,
        },
    )

    mdef = next((m for m in method_defs if m["method_name"] == decision["method_name"]), None)
    if mdef is None:
        decision = {
            "method_name": "ALERT_CHECK_SENSOR",
            "reason": "method not found",
            "args": {},
            "confidence": 0.0,
        }
        mdef = next(m for m in method_defs if m["method_name"] == "ALERT_CHECK_SENSOR")

    # 参数补默认+裁剪
    args, arg_warnings = clamp_args(decision.get("args", {}), mdef.get("args_schema", {}))

    # 约束校验
    ok, msg = check_constraints(unit_id, decision["method_name"], mdef, state_with_A)
    final_method = decision["method_name"]
    degraded_to = None

    # 降级：校验失败或信心低
    if (not ok) or (decision.get("confidence", 0) < 0.5):
        degraded_to = "ALERT_CHECK_SENSOR" if not quality["is_good"] else "NO_OP_WAIT"
        final_method = degraded_to
        args = {}
        msg = f"degraded: ok={ok}, confidence={decision.get('confidence')}, quality={quality}"

    # 执行
    exec_res = execute_method(unit_id, final_method, args)
    record_action(unit_id, final_method, extra={"reason": decision.get("reason", ""), "degraded_to": degraded_to})

    append_jsonl(
        EXEC_LOG,
        {
            "unit_id": unit_id,
            "scenario": scenario,
            "at": at,
            "vision_meta": vision_meta,
            "decision": decision,
            "validated": ok,
            "validate_msg": msg,
            "arg_warnings": arg_warnings,
            "final_method": final_method,
            "degraded_to": degraded_to,
            "exec_res": exec_res,
        },
    )

    return {
        "state": state_with_A,
        "predictions": predictions,
        "quality": quality,
        "decision": decision,
        "validated": ok,
        "validate_msg": msg,
        "arg_warnings": arg_warnings,
        "final_method": final_method,
        "degraded_to": degraded_to,
        "exec_res": exec_res,
        "vision_meta": vision_meta,
    }


@app.post("/run_with_image_group")
def run_with_image_group(
    scenario: str = "seedling_demo",
    unit_id: str = "demo-unit",
    at: str | None = None,
    date: str | None = None,
    limit: int | None = 20,
):
    """
    Use local dataset folder images grouped by date (YYYY-MM-DD prefix).
    If date is omitted, uses the first available group.
    """
    root = get_default_image_root()
    image_paths = pick_group_files(root, date=date, limit=limit)
    if not image_paths:
        return {
            "error": "no_images_found",
            "root": str(root),
            "hint": "Check VISION_IMAGE_ROOT or ensure images exist under the dataset folder.",
        }

    payload = get_sensor_payload(scenario)
    state = build_state_from_payload(payload, current_time=at)
    quality = data_quality_flags(state)

    pred_vision = predict_vision(state, image_paths=image_paths)
    pred_mech = predict_mechanistic(state)
    state_with_A = dict(state)
    state_with_A["photosynthesis_A"] = pred_mech["photosynthesis_A"]

    predictions = {"model_vision": pred_vision, "model_mechanistic": pred_mech}

    method_defs = load_methods()
    allowed = methods_to_allowed_cards(method_defs)

    rule_context = build_rule_context(state_with_A, predictions)
    decision = decide_with_gpt(
        model=GPT_MODEL,
        state=state_with_A,
        predictions=predictions,
        allowed_methods=allowed,
        quality=quality,
        rule_context=rule_context,
        recent_actions=[],
    )

    append_jsonl(
        DECISION_LOG,
        {
            "unit_id": unit_id,
            "scenario": scenario,
            "at": at,
            "state": state_with_A,
            "predictions": predictions,
            "rule_context": rule_context,
            "allowed_methods": allowed,
            "quality": quality,
            "decision": decision,
            "image_group": {"root": str(root), "date": date, "limit": limit, "count": len(image_paths)},
        },
    )

    mdef = next((m for m in method_defs if m["method_name"] == decision["method_name"]), None)
    if mdef is None:
        decision = {"method_name": "ALERT_CHECK_SENSOR", "reason": "method not found", "args": {}, "confidence": 0.0}
        mdef = next(m for m in method_defs if m["method_name"] == "ALERT_CHECK_SENSOR")

    args, arg_warnings = clamp_args(decision.get("args", {}), mdef.get("args_schema", {}))
    ok, msg = check_constraints(unit_id, decision["method_name"], mdef, state_with_A)
    final_method = decision["method_name"]
    degraded_to = None

    if (not ok) or (decision.get("confidence", 0) < 0.5):
        degraded_to = "ALERT_CHECK_SENSOR" if not quality["is_good"] else "NO_OP_WAIT"
        final_method = degraded_to
        args = {}
        msg = f"degraded: ok={ok}, confidence={decision.get('confidence')}, quality={quality}"

    exec_res = execute_method(unit_id, final_method, args)
    record_action(unit_id, final_method, extra={"reason": decision.get("reason", ""), "degraded_to": degraded_to})

    append_jsonl(
        EXEC_LOG,
        {
            "unit_id": unit_id,
            "scenario": scenario,
            "at": at,
            "decision": decision,
            "validated": ok,
            "validate_msg": msg,
            "arg_warnings": arg_warnings,
            "final_method": final_method,
            "degraded_to": degraded_to,
            "exec_res": exec_res,
            "image_group": {"root": str(root), "date": date, "limit": limit, "count": len(image_paths)},
        },
    )

    return {
        "state": state_with_A,
        "predictions": predictions,
        "quality": quality,
        "decision": decision,
        "validated": ok,
        "validate_msg": msg,
        "arg_warnings": arg_warnings,
        "final_method": final_method,
        "degraded_to": degraded_to,
        "exec_res": exec_res,
        "image_group": {"root": str(root), "date": date, "limit": limit, "count": len(image_paths)},
    }


@app.post("/run_with_image")
async def run_with_image(
    scenario: str = Form("seedling_demo"),
    unit_id: str = Form("demo-unit"),
    at: str | None = Form(None),
    image: UploadFile = File(...),
):
    payload = get_sensor_payload(scenario)
    state = build_state_from_payload(payload, current_time=at)
    quality = data_quality_flags(state)

    image_bytes = await image.read()

    # 本地模型（视觉使用 YOLO 权重 best0501.pt）
    pred_vision = predict_vision(state, image_bytes=image_bytes)
    pred_mech = predict_mechanistic(state)
    state_with_A = dict(state)
    state_with_A["photosynthesis_A"] = pred_mech["photosynthesis_A"]

    predictions = {"model_vision": pred_vision, "model_mechanistic": pred_mech}

    method_defs = load_methods()
    allowed = methods_to_allowed_cards(method_defs)

    rule_context = build_rule_context(state_with_A, predictions)
    decision = decide_with_gpt(
        model=GPT_MODEL,
        state=state_with_A,
        predictions=predictions,
        allowed_methods=allowed,
        quality=quality,
        rule_context=rule_context,
        recent_actions=[],
    )

    append_jsonl(
        DECISION_LOG,
        {
            "unit_id": unit_id,
            "scenario": scenario,
            "at": at,
            "state": state_with_A,
            "predictions": predictions,
            "rule_context": rule_context,
            "allowed_methods": allowed,
            "quality": quality,
            "decision": decision,
            "image": {"filename": image.filename, "content_type": image.content_type, "bytes": len(image_bytes)},
        },
    )

    mdef = next((m for m in method_defs if m["method_name"] == decision["method_name"]), None)
    if mdef is None:
        decision = {"method_name": "ALERT_CHECK_SENSOR", "reason": "method not found", "args": {}, "confidence": 0.0}
        mdef = next(m for m in method_defs if m["method_name"] == "ALERT_CHECK_SENSOR")

    args, arg_warnings = clamp_args(decision.get("args", {}), mdef.get("args_schema", {}))
    ok, msg = check_constraints(unit_id, decision["method_name"], mdef, state_with_A)
    final_method = decision["method_name"]
    degraded_to = None

    if (not ok) or (decision.get("confidence", 0) < 0.5):
        degraded_to = "ALERT_CHECK_SENSOR" if not quality["is_good"] else "NO_OP_WAIT"
        final_method = degraded_to
        args = {}
        msg = f"degraded: ok={ok}, confidence={decision.get('confidence')}, quality={quality}"

    exec_res = execute_method(unit_id, final_method, args)
    record_action(unit_id, final_method, extra={"reason": decision.get("reason", ""), "degraded_to": degraded_to})

    append_jsonl(
        EXEC_LOG,
        {
            "unit_id": unit_id,
            "scenario": scenario,
            "at": at,
            "decision": decision,
            "validated": ok,
            "validate_msg": msg,
            "arg_warnings": arg_warnings,
            "final_method": final_method,
            "degraded_to": degraded_to,
            "exec_res": exec_res,
            "image": {"filename": image.filename, "content_type": image.content_type, "bytes": len(image_bytes)},
        },
    )

    return {
        "state": state_with_A,
        "predictions": predictions,
        "quality": quality,
        "decision": decision,
        "validated": ok,
        "validate_msg": msg,
        "arg_warnings": arg_warnings,
        "final_method": final_method,
        "degraded_to": degraded_to,
        "exec_res": exec_res,
    }
