from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List
import json


def load_rule_kb(path: str = "configs/rule_kb.json") -> Dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {"leaf_to_stage": {}, "rules": {}}
    return json.loads(p.read_text(encoding="utf-8"))


def infer_stage(state: Dict[str, Any], predictions: Dict[str, Any], kb: Dict[str, Any] | None = None) -> Dict[str, Any]:
    kb = kb or {"leaf_to_stage": {}}
    leaf_to_stage = kb.get("leaf_to_stage", {}) if isinstance(kb, dict) else {}
    leaf_age = float(state.get("static", {}).get("leaf_age", state.get("leaf_age", 0.0) or 0.0))
    vis_key_period = (
        predictions.get("model_vision", {})
        .get("vision_features", {})
        .get("key_period_name")
    )
    vis_leaf_stage = (
        predictions.get("model_vision", {})
        .get("vision_features", {})
        .get("leaf_stage")
    )
    vis_rule_stage = (
        predictions.get("model_vision", {})
        .get("vision_features", {})
        .get("rule_stage")
    )

    # Priority: explicit period from vision mock/measurement -> leaf-stage mapping -> explicit rule_stage -> leaf_age fallback
    if vis_key_period:
        stage = str(vis_key_period)
    elif vis_leaf_stage and isinstance(leaf_to_stage, dict) and vis_leaf_stage in leaf_to_stage:
        stage = str(leaf_to_stage.get(vis_leaf_stage))
    elif vis_rule_stage:
        stage = str(vis_rule_stage)
    else:
        if leaf_age < 2.0:
            stage = "第一完全叶伸长期"
        elif leaf_age < 3.5:
            stage = "离乳期"
        else:
            stage = "移栽期"

    return {
        "stage": stage,
        "leaf_age": leaf_age,
        "vision_key_period": vis_key_period,
        "vision_leaf_stage": vis_leaf_stage,
        "vision_rule_stage": vis_rule_stage,
    }


def build_rule_context(state: Dict[str, Any], predictions: Dict[str, Any], kb: Dict[str, Any] | None = None) -> Dict[str, Any]:
    kb = kb or load_rule_kb()
    inferred = infer_stage(state, predictions, kb=kb)
    stage = inferred["stage"]

    selected: Dict[str, List[Dict[str, Any]]] = {}
    rules = kb.get("rules", {})
    for category, items in rules.items():
        if not isinstance(items, list):
            continue
        hits = []
        for r in items:
            if not isinstance(r, dict):
                continue
            r_stage = str(r.get("stage", ""))
            # Keep stage-matched rules + globally relevant tags
            if (stage in r_stage) or any(k in r_stage for k in ["育秧期间", "大棚管理", "夜间", "补光", "积温带", "移栽前"]):
                hits.append(
                    {
                        "stage": r_stage,
                        "condition": r.get("condition"),
                        "operator": r.get("operator"),
                        "value": r.get("value"),
                        "action": r.get("action"),
                    }
                )
        if hits:
            selected[category] = hits

    return {
        "inferred_stage": inferred,
        "rule_summary": selected,
    }
