from typing import Dict, List, Any
import yaml
from pathlib import Path


def load_methods(path: str = "configs/methods.yaml") -> List[Dict[str, Any]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return data["methods"]


def methods_to_allowed_cards(methods: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "method_name": m["method_name"],
            "desc": m.get("desc", ""),
            "args_schema": m.get("args_schema", {}),
            "constraints": m.get("constraints", {}),
        }
        for m in methods
    ]
