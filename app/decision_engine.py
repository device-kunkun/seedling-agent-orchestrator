from __future__ import annotations

from typing import Dict, List, Any, Optional
import json
import os

def _make_client() -> Any:
    """Create an OpenAI-compatible client entirely from environment variables."""
    from openai import OpenAI

    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required when DECISION_MODE=openai")

    client_options: Dict[str, Any] = {"api_key": api_key}
    base_url = os.environ.get("OPENAI_BASE_URL")
    if base_url:
        client_options["base_url"] = base_url
    return OpenAI(**client_options)



# =========================================================
# 2. 构建工具（函数）定义：choose_method
# =========================================================
def build_choose_method_tool(allowed_methods: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    定义一个函数工具：
    - 模型只能调用它，且只能调用一次
    - method_name 做 enum 硬约束
    """
    enum = [m["method_name"] for m in allowed_methods]

    return {
        "name": "choose_method",  # 部分兼容节点要求顶层也有 name
        "type": "function",
        "function": {
            "name": "choose_method",
            "description": "Choose exactly ONE method from allowed methods for greenhouse/seedling control.",
            "parameters": {
                "type": "object",
                "properties": {
                    "method_name": {"type": "string", "enum": enum},
                    "reason": {
                        "type": "string",
                        "description": "Concise explanation referencing state/predictions.",
                    },
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "args": {"type": "object", "description": "Optional parameters for the chosen method."},
                },
                "required": ["method_name", "reason", "confidence"],
                "additionalProperties": False,
            },
        },
    }


def build_json_schema(allowed_methods: List[Dict[str, Any]]) -> Dict[str, Any]:
    """用于 JSON 文本兜底时的 schema 定义（不调用 response_format）。"""
    enum = [m["method_name"] for m in allowed_methods]
    return {
        "name": "decision",
        "schema": {
            "type": "object",
            "properties": {
                "method_name": {"type": "string", "enum": enum},
                "reason": {"type": "string"},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "args": {"type": "object"},
            },
            "required": ["method_name", "reason", "confidence"],
            "additionalProperties": False,
        },
    }


def _extract_tool_args_chat(resp: Any) -> Dict[str, Any]:
    """
    兼容 chat.completions 的 tool_calls 结构（choices[].message.tool_calls）。
    """
    choices = getattr(resp, "choices", None)
    if not choices:
        raise RuntimeError("Empty chat.completions choices")
    for ch in choices:
        msg = getattr(ch, "message", None)
        tool_calls = getattr(msg, "tool_calls", None) if msg else None
        if not tool_calls:
            continue
        for tc in tool_calls:
            if getattr(tc, "function", None) and getattr(tc.function, "name", None) == "choose_method":
                args = getattr(tc.function, "arguments", None) or getattr(tc.function, "args", None)
                if args is not None:
                    return _ensure_dict(args)
    raise RuntimeError("No choose_method tool call found in chat.completions response.")


# =========================================================
# 3. 从 Responses 返回中提取工具调用参数
#    （兼容不同 OpenAI / 代理实现）
# =========================================================
def _extract_tool_args(resp: Any) -> Dict[str, Any]:
    """
    从 responses 返回结构中提取 choose_method 的 arguments。
    兼容形态：
      - item.type == "tool_call"
      - item.content[].type == "tool_call"
      - item.content[].tool_call（官方 responses 形态）
    """
    output = getattr(resp, "output", None)
    if not output:
        raise RuntimeError("Empty response.output")

    for item in output:
        # 情况 1：item 本身就是 tool_call
        if getattr(item, "type", None) == "tool_call" and getattr(item, "name", None) == "choose_method":
            args = getattr(item, "arguments", None) or getattr(item, "args", None)
            if args is not None:
                return _ensure_dict(args)

        # 情况 2：tool_call 在 content 列表内
        content = getattr(item, "content", None)
        if isinstance(content, list):
            for c in content:
                if getattr(c, "type", None) == "tool_call" and getattr(c, "name", None) == "choose_method":
                    args = getattr(c, "arguments", None) or getattr(c, "args", None)
                    if args is not None:
                        return _ensure_dict(args)
                # 情况 3：官方 responses 形态，tool_call 嵌套在 content 元素里
                tc = getattr(c, "tool_call", None)
                if tc and getattr(tc, "name", None) == "choose_method":
                    args = getattr(tc, "arguments", None) or getattr(tc, "args", None)
                    if args is not None:
                        return _ensure_dict(args)

    raise RuntimeError("No choose_method tool call found in response.")


def _ensure_dict(args: Any) -> Dict[str, Any]:
    """工具调用参数可能是 dict，也可能是 JSON 字符串。"""
    if isinstance(args, dict):
        return args
    if isinstance(args, str):
        return json.loads(args)
    raise TypeError(f"Unexpected tool arguments type: {type(args)}")


def _compact_predictions_for_gpt(predictions: Dict[str, Any]) -> Dict[str, Any]:
    """
    Reduce token usage and improve decision stability.
    Keep mechanistic outputs; for vision keep only summary + vision_features (drop per-image boxes).
    """
    out: Dict[str, Any] = {}

    mech = predictions.get("model_mechanistic")
    if isinstance(mech, dict):
        out["model_mechanistic"] = mech

    vis = predictions.get("model_vision")
    if isinstance(vis, dict):
        out["model_vision"] = {
            "vision_enabled": vis.get("vision_enabled"),
            "vision_model_path": vis.get("vision_model_path"),
            "summary": vis.get("summary"),
            "vision_features": vis.get("vision_features"),
            "vision_note": vis.get("vision_note"),
            "vision_error": vis.get("vision_error"),
        }

    for k, v in predictions.items():
        if k in out:
            continue
        if isinstance(v, dict):
            vv = dict(v)
            vv.pop("per_image", None)
            vv.pop("boxes", None)
            out[k] = vv
        else:
            out[k] = v

    return out


# =========================================================
# 4. 决策入口：对外暴露的函数
# =========================================================
def _mock_decision(
    state: Dict[str, Any],
    predictions: Dict[str, Any],
    allowed_methods: List[Dict[str, Any]],
    quality: Dict[str, Any],
) -> Dict[str, Any]:
    """Return a deterministic offline decision for demos and smoke tests."""
    names = [item.get("method_name") for item in allowed_methods]
    quality_bad = not quality.get("is_good", True) or bool(quality.get("flags"))
    vision = predictions.get("model_vision", {})
    vision_features = vision.get("vision_features", {}) if isinstance(vision, dict) else {}
    mock_flags = vision_features.get("mock_flags", {}) if isinstance(vision_features, dict) else {}
    vision_abnormal = bool(mock_flags.get("is_abnormal"))
    vision_unavailable = isinstance(vision, dict) and vision.get("vision_enabled") is False

    if quality_bad and "ALERT_CHECK_SENSOR" in names:
        method_name = "ALERT_CHECK_SENSOR"
        reason = "Mock policy selected a sensor check because data-quality flags are present."
        confidence = 0.85
    elif (vision_abnormal or vision_unavailable) and "ALERT_CHECK_SENSOR" in names:
        method_name = "ALERT_CHECK_SENSOR"
        case_id = vision.get("case_id") or mock_flags.get("case_id") or "unknown"
        reason = (
            "Mock policy selected a manual check because the offline vision case "
            f"'{case_id}' is unavailable or marked abnormal."
        )
        confidence = 0.82
    elif "NO_OP_WAIT" in names:
        method_name = "NO_OP_WAIT"
        reason = (
            "Mock policy keeps the system stable while demonstrating the closed loop; "
            f"temperature={state.get('temp_c')}, humidity={state.get('humidity')}."
        )
        confidence = 0.72
    elif names:
        method_name = names[0]
        reason = "Mock policy selected the first method from the validated allow-list."
        confidence = 0.6
    else:
        method_name = "NO_OP_WAIT"
        reason = "Mock policy found no configured methods and returned a safe no-op."
        confidence = 0.0

    return {
        "method_name": method_name,
        "reason": reason,
        "confidence": confidence,
        "args": {},
    }


def decide_with_gpt(
    model: str,
    state: Dict[str, Any],
    predictions: Dict[str, Any],
    allowed_methods: List[Dict[str, Any]],
    quality: Dict[str, Any],
    rule_context: Dict[str, Any] | None = None,
    recent_actions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    返回结构：
    {
        "method_name": "...",
        "reason": "...",
        "confidence": 0.73,
        "args": {...}
    }
    """
    if os.environ.get("DECISION_MODE", "mock").strip().lower() == "mock":
        return _mock_decision(state, predictions, allowed_methods, quality)

    client = _make_client()

    system = (
        "你是一个温室/育秧环境的决策引擎（只负责选择动作，不直接执行）。\n"
        "你必须调用 choose_method 函数，且只能调用一次。\n"
        "method_name 必须来自 allowed_methods（白名单），禁止输出白名单之外的方法。\n"
        "\n"
        "输入包含：\n"
        "- state：传感器特征与统计，包含 photosynthesis_A（机理模型结果已合并到 state）。\n"
        "- predictions.model_mechanistic：机理模型输出（par_umol, photosynthesis_A）。\n"
        "- predictions.model_vision：视觉摘要输出，包含 vision_features（苗情阶段与关键指标）。\n"
        "- rule_context：农业规则知识库筛选后的相关规则摘要（按当前阶段提取）。\n"
        "- quality：数据质量 flags/is_good。\n"
        "\n"
        "决策规则：\n"
        "- 若 quality.is_good=false 或 quality.flags 非空：优先选择 ALERT_CHECK_SENSOR（除非白名单没有）。\n"
        "- 若信息不足/不确定：优先选择 NO_OP_WAIT 或 ALERT_CHECK_SENSOR。\n"
        "- reason 必须引用关键字段，例如 state.temp_c、state.soil_moisture、state.humidity、"
        "state.par_umol、state.photosynthesis_A、predictions.model_vision.vision_features.stage_cn、"
        "predictions.model_vision.vision_features.key_period_name、"
        "predictions.model_vision.vision_features.standard_temp_c_range、"
        "predictions.model_vision.vision_features.management_focus、"
        "predictions.model_vision.vision_features.observed_profile.leaf_age、"
        "predictions.model_vision.vision_features.observed_profile.height_mm、"
        "predictions.model_vision.vision_features.observed_profile.temp_avg_c、"
        "predictions.model_vision.vision_features.observed_profile.humidity_avg_pct、"
        "rule_context.rule_summary。\n"
        "- confidence 取 0~1；不确定时给低值并选保守动作。\n"
        "- args 可为空；如提供必须与该方法匹配。\n"
        "不要输出任何与函数调用无关的文本。"
    )

    predictions_gpt = _compact_predictions_for_gpt(predictions)

    user_payload = {
        "state": state,
        "predictions": predictions_gpt,
        "rule_context": rule_context or {},
        "quality": quality,
        "recent_actions": recent_actions or [],
        "allowed_methods": allowed_methods,
    }

    tools = [build_choose_method_tool(allowed_methods)]
    schema = build_json_schema(allowed_methods)

    # 1) 尝试 responses + tools（带 tool_choice）
    try:
        resp = client.responses.create(
            model=model,
            input=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            tool_choice={"type": "function", "function": {"name": "choose_method"}},
            temperature=0.2,
            max_output_tokens=200,
        )
        decision = _extract_tool_args(resp)
        decision.setdefault("args", {})
        return decision
    except Exception as e_first:
        last_err = e_first

    # 2) 兼容 responses 不支持 tool_choice 的情况（移除 tool_choice）
    try:
        resp = client.responses.create(
            model=model,
            input=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            temperature=0.2,
            max_output_tokens=200,
        )
        decision = _extract_tool_args(resp)
        decision.setdefault("args", {})
        return decision
    except Exception as e_second:
        last_err = e_second

    # 3) 再兜底：使用 chat.completions + function calling
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=[{"type": "function", "function": tools[0]["function"]}],
            tool_choice={"type": "function", "function": {"name": "choose_method"}},
            temperature=0.2,
            max_tokens=200,
        )
        decision = _extract_tool_args_chat(resp)
        decision.setdefault("args", {})
        return decision
    except Exception as e_third:
        last_err = e_third

    # 4) 最终兜底：让模型直接输出 JSON（无 tool 调用，靠提示）
    try:
        prompt = (
            system
            + "\n请直接输出一个 JSON，字段包括 method_name（从 allowed_methods 里选）、reason、confidence、args。"
        )
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            temperature=0.2,
            max_tokens=200,
        )
        text = resp.choices[0].message.content or "{}"
        data = json.loads(text)
        if isinstance(data, dict):
            data.setdefault("args", {})
            return data
    except Exception as e_fourth:
        last_err = e_fourth

    return {
        "method_name": "ALERT_CHECK_SENSOR",
        "reason": f"tool/parse failed: {last_err}",
        "confidence": 0.0,
        "args": {},
    }
